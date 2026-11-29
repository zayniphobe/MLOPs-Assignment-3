import json
from datetime import date, datetime, timedelta, timezone
from importlib import import_module
from math import sin

import pytest

from src.etl_fetch import write_json
from src.pipeline_steps import prepare_features, train_candidate

api = import_module("app.app")


def test_features_and_validation_gate(tmp_path):
    end = date(2026, 11, 29)
    raw, features, candidate = (
        tmp_path / name for name in ("raw", "features", "model")
    )
    candles = []
    for index in range(41):
        day = end - timedelta(days=40 - index)
        stamp = datetime.combine(day, datetime.min.time(), timezone.utc).timestamp()
        price = 100 + index + 5 * sin(index)
        candles.append([stamp, price - 1, price + 1, price, price, 1000])
    write_json(raw, {"as_of": end.isoformat(), "candles": candles[::-1]})
    prepare_features(raw, features)

    result = json.loads(features.read_text())["features"]
    assert len(result) == 40
    assert result[-1]["ma30"] is not None
    assert result[-1]["volatility7"] > 0
    assert result[-1]["target_close"] is None
    with pytest.raises(ValueError, match="validation failed"):
        train_candidate(features, candidate, 0.001)
    assert not candidate.exists()
    model = train_candidate(features, candidate, 15)
    assert model["validation"]["end_date"] == "2026-11-28"
    assert candidate.exists()


def test_reload_and_new_forecast_without_restart(tmp_path, monkeypatch):
    active = tmp_path / "active.json"
    monkeypatch.setenv("ACTIVE_MODEL_PATH", str(active))
    monkeypatch.setenv("MODEL_RELOAD_TOKEN", "test-token")
    app = api.create_app()
    client = app.test_client()
    assert client.post("/reload").status_code == 401
    seed = json.loads(api.MODEL_PATH.read_text())
    assert client.get("/health").json["model_version"] == seed["version"]
    write_json(active, {**seed, "version": "new-model"})
    headers = {"Authorization": "Bearer test-token"}
    assert client.post("/reload", headers=headers).json["model_version"] == "new-model"
    assert client.get("/health").json["model_version"] == "new-model"
    assert client.post("/predict", json={}).json["model_version"] == "new-model"
