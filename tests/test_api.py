from datetime import date, timedelta
from importlib import import_module

import pytest

api = import_module("app.app")


@pytest.fixture
def client():
    return api.app.test_client()


def test_health_and_metrics(client):
    health = client.get("/health")
    metrics = client.get("/metrics")

    assert health.status_code == metrics.status_code == 200
    assert health.json["status"] == "ok"
    assert health.json["uptime_seconds"] >= 0
    assert health.json["model_version"] == metrics.json["model_version"]
    validation = metrics.json["validation"]
    assert validation["rmse"] >= validation["mae"] >= 0
    assert validation["mape"] >= 0


def test_default_forecast_has_seven_consecutive_dates(client):
    response = client.post("/predict", json={})
    assert response.status_code == 200
    assert response.json["currency"] == "USD"
    last_date = date.fromisoformat(
        client.get("/metrics").json["validation"]["end_date"]
    )
    forecast = response.json["forecast"]
    assert [point["date"] for point in forecast] == [
        (last_date + timedelta(days=offset)).isoformat() for offset in range(1, 8)
    ]
    assert all(point["closing_price"] > 0 for point in forecast)


def test_custom_history_and_horizon(client):
    payload = {"forecast_days": 2, "history": [60000, 61000], "last_date": "2025-01-01"}
    response = client.post("/predict", json=payload)

    assert response.status_code == 200
    assert [point["date"] for point in response.json["forecast"]] == [
        "2025-01-02",
        "2025-01-03",
    ]
    payload["history"] = [120000, 122000]
    doubled = client.post("/predict", json=payload).json["forecast"]
    assert doubled[0]["closing_price"] == pytest.approx(
        2 * response.json["forecast"][0]["closing_price"], abs=0.02
    )


@pytest.mark.parametrize(
    "data",
    [
        "null",
        "{",
        "[]",
        '{"forecast_days": 0}',
        '{"forecast_days": true}',
        '{"forecast_days": 31}',
        '{"history": null}',
        '{"history": [50000]}',
        '{"history": [50000, "51000"]}',
        '{"history": [50000, 1e999]}',
        '{"history": [50000, -1]}',
        '{"history": [50000, 51000], "last_date": "2025-02-30"}',
        '{"history": [50000, 51000], "last_date": "9999-12-31"}',
        '{"last_date": "2025-01-01"}',
        '{"typo": 7}',
    ],
)
def test_invalid_payloads_return_json(client, data):
    response = client.post("/predict", data=data, content_type="application/json")
    assert response.status_code == 400
    assert response.json["error"]


def test_missing_json_returns_400(client):
    assert client.post("/predict").status_code == 400


def test_prediction_failure_returns_json_without_internal_detail(client, monkeypatch):
    def fail(*args):
        raise ArithmeticError("private model details")

    monkeypatch.setattr(api, "forecast", fail)
    response = client.post("/predict", json={})
    assert response.status_code == 500
    assert response.json == {"error": "The server could not complete the request."}
