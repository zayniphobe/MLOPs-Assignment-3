import os
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from airflow.sdk import dag, get_current_context, task

from src.etl_fetch import fetch_candles
from src.pipeline_steps import prepare_features, publish_model, train_candidate


@dag(
    schedule="15 0 * * *",
    start_date=datetime(2026, 11, 29, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
    tags=["btc"],
)
def btc_etl_pipeline():
    @task
    def fetch_data() -> str:
        context = get_current_context()
        run_key = sha256(context["run_id"].encode()).hexdigest()[:16]
        directory = Path(os.environ.get("BTC_PIPELINE_DIR", "/pipeline"))
        # Manual runs in Airflow 3 have no data interval, so use today's date.
        interval_end = context.get("data_interval_end")
        as_of = (interval_end or datetime.now(timezone.utc)).date()
        override = context["dag_run"].conf.get("as_of")
        if override:
            as_of = date.fromisoformat(override)
        raw_path = directory / "runs" / run_key / "raw.json"
        fetch_candles(raw_path, as_of)
        return str(raw_path)

    @task
    def build_features(raw_path: str) -> str:
        raw = Path(raw_path)
        features = raw.with_name("features.json")
        prepare_features(raw, features)
        return str(features)

    @task
    def train_and_validate(feature_path: str) -> str:
        features = Path(feature_path)
        model_path = features.with_name("candidate.json")
        max_mape = float(os.environ.get("BTC_MAX_MAPE", "15"))
        train_candidate(features, model_path, max_mape)
        return str(model_path)

    @task
    def reload_api(model_path: str) -> None:
        publish_model(
            Path(model_path),
            Path(os.environ.get("BTC_PIPELINE_DIR", "/pipeline")),
            os.environ.get("BTC_RELOAD_URL", "http://api:5000/reload"),
            os.environ["MODEL_RELOAD_TOKEN"],
        )

    reload_api(train_and_validate(build_features(fetch_data())))


btc_etl_pipeline()
