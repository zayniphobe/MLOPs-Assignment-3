import json
import os
from datetime import date, timedelta
from hmac import compare_digest
from math import isfinite
from pathlib import Path
from time import monotonic

from flask import Flask, jsonify, request
from werkzeug.exceptions import (
    BadRequest,
    HTTPException,
    InternalServerError,
    NotFound,
    Unauthorized,
)

from app.forecast import forecast

MODEL_PATH = Path(__file__).parent / "models" / "btc.json"


def prediction_input(payload: object, model: dict) -> tuple[int, list[float], date]:
    if not isinstance(payload, dict):
        raise BadRequest("Send a JSON object. Use {} for the default forecast.")

    unknown = payload.keys() - {"forecast_days", "history", "last_date"}
    if unknown:
        raise BadRequest(f"Unknown fields: {', '.join(sorted(unknown))}")

    days = payload.get("forecast_days", 7)
    if type(days) is not int or not 1 <= days <= 30:
        raise BadRequest("forecast_days must be an integer from 1 to 30.")

    if "history" not in payload:
        if "last_date" in payload:
            raise BadRequest("last_date can only be set with history.")
        return days, model["recent_closes"], date.fromisoformat(model["last_date"])

    closes = payload["history"]
    if not isinstance(closes, list) or not 2 <= len(closes) <= 366:
        raise BadRequest("history must contain 2 to 366 daily closing prices.")
    if any(
        type(close) not in (int, float)
        or not 0.01 <= close <= 1_000_000_000
        or not isfinite(close)
        for close in closes
    ):
        raise BadRequest("Each closing price must be a number from 0.01 to 1000000000.")

    value = payload.get("last_date", model["last_date"])
    try:
        last_date = date.fromisoformat(value)
        if value != last_date.isoformat():
            raise ValueError
        last_date + timedelta(days=days)
    except (TypeError, ValueError, OverflowError) as error:
        raise BadRequest(
            "last_date must be a valid date in YYYY-MM-DD format."
        ) from error

    return days, closes, last_date


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    model_path = Path(os.environ.get("MODEL_PATH", MODEL_PATH))
    seed_model = json.loads(model_path.read_text(encoding="utf-8"))
    active_path = os.environ.get("ACTIVE_MODEL_PATH")
    reload_token = os.environ.get("MODEL_RELOAD_TOKEN")
    model_stage = os.environ.get("MODEL_STAGE", "production")
    app.logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    started_at = monotonic()

    def current_model() -> dict:
        if active_path:
            try:
                return json.loads(Path(active_path).read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
        return seed_model

    @app.errorhandler(HTTPException)
    def http_error(error):
        response = error.get_response()
        message = error.description
        if error.code == 500:
            message = "The server could not complete the request."
        response.set_data(app.json.dumps({"error": message}))
        response.content_type = "application/json"
        return response

    @app.get("/health")
    def health():
        return jsonify(
            status="ok",
            uptime_seconds=round(monotonic() - started_at, 2),
            model_version=current_model()["version"],
            model_stage=model_stage,
        )

    @app.get("/metrics")
    def metrics():
        model = current_model()
        return jsonify(
            model_version=model["version"],
            validation=model["validation"],
        )

    @app.post("/predict")
    def predict():
        if not request.is_json:
            raise BadRequest("Send a JSON object with Content-Type application/json.")
        model = current_model()
        days, closes, last_date = prediction_input(request.get_json(), model)
        try:
            prices = forecast(closes, model["intercept"], model["slope"], days)
        except (ArithmeticError, ValueError) as error:
            app.logger.exception("could not calculate forecast")
            raise InternalServerError() from error

        return jsonify(
            currency="USD",
            model_version=model["version"],
            forecast=[
                {
                    "date": (last_date + timedelta(days=offset)).isoformat(),
                    "closing_price": round(price, 2),
                }
                for offset, price in enumerate(prices, start=1)
            ],
        )

    @app.post("/reload")
    def reload_model():
        if not reload_token or not active_path:
            raise NotFound()
        authorization = request.headers.get("Authorization", "")
        if not compare_digest(
            authorization.encode(), f"Bearer {reload_token}".encode()
        ):
            raise Unauthorized()
        return jsonify(model_version=current_model()["version"])

    return app


app = create_app()
