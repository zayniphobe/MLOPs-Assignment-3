import json
import os
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen

from airflow.sdk import dag, get_current_context, task

from src.etl_fetch import fetch_candles, read_json, write_json
from src.pipeline_steps import prepare_features, train_candidate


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
        as_of = context["data_interval_end"].date()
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
        model = read_json(Path(model_path))
        directory = Path(os.environ.get("BTC_PIPELINE_DIR", "/pipeline"))
        active_file = directory / "active" / "btc.json"
        if (
            active_file.exists()
            and read_json(active_file)["last_date"] > model["last_date"]
        ):
            raise ValueError("an older candidate cannot replace the current model")

        registry_file = directory / "registry" / f"{model['version']}.json"
        write_json(registry_file, model)
        write_json(active_file, model)

        request = Request(
            os.environ.get("BTC_RELOAD_URL", "http://api:5000/reload"),
            headers={"Authorization": f"Bearer {os.environ['MODEL_RELOAD_TOKEN']}"},
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            loaded = json.load(response)
        if loaded["model_version"] != model["version"]:
            raise RuntimeError("Flask reported a different model version")
        print(f"registered {registry_file} and confirmed {loaded['model_version']}")

    reload_api(train_and_validate(build_features(fetch_data())))


btc_etl_pipeline()
