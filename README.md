# Bitcoin Forecast API

We trained a small autoregressive model on daily Bitcoin closing prices from Coinbase Exchange. The Flask API uses the saved model to forecast the next seven closing prices in USD. It starts without downloading data. The model was scored on the last seven completed days before we fitted the saved version on all available candles.

## Run the API

From the repository root, use Python 3.12 and run the following commands.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
gunicorn --bind 127.0.0.1:5000 --workers 2 app.app:app
```

Send these requests from another terminal.

```sh
curl -sS http://localhost:5000/health
curl -sS http://localhost:5000/metrics
curl -sS -H 'Content-Type: application/json' -d '{}' http://localhost:5000/predict
curl -sS -H 'Content-Type: application/json' \
  -d '{"forecast_days":2,"history":[59300,59700],"last_date":"2026-11-28"}' \
  http://localhost:5000/predict
```

The health endpoint returns the model version and the uptime of the worker that answered. The metrics endpoint returns the validation dates, MAE and RMSE in dollars, and MAPE as a percentage.

Pass an empty JSON object for seven days or set `forecast_days` from 1 to 30. You can also pass 2 to 366 consecutive daily closes in chronological order. The model uses the last two prices to start the forecast. If you omit `last_date`, the forecast starts the day after the saved model's last candle. Invalid requests return a JSON error with status 400. An unexpected forecast failure returns a JSON error with status 500.

Run the same checks GitHub runs.

```sh
python -m black --check app src tests
python -m flake8 app src tests
python -m pytest -q
```

To refresh the model manually, run `python -m src.train_forecast` and restart Gunicorn. To use a saved Coinbase response, pass `--candles path/to/candles.json`.

## Run the local stack

```sh
docker compose up --build -d --wait
docker compose ps
```

Flask is on `http://localhost:5000` and Airflow is on `http://localhost:8080`. Airflow uses Postgres as its metadata database. Use `docker compose logs airflow` to find the local admin password. The Compose database credentials are for this local stack. Stop it with `docker compose down`.

## How publishing works

GitHub Actions checks formatting, lint, and tests for pushes to `main` and for pull requests. When those checks pass on `main`, the workflow uses GitHub's automatic token to publish the Docker image to GHCR with the full commit SHA and `latest`.

```sh
docker pull ghcr.io/zayniphobe/mlops-assignment-3:latest
```

## Run the daily Airflow pipeline

Start Compose from this branch. Airflow runs the DAG named `btc_etl_pipeline`
every day at 00:15 UTC. To try it immediately, run these commands.

```sh
docker compose up --build -d --wait
docker compose exec airflow airflow dags test btc_etl_pipeline
curl -sS http://localhost:5000/health
curl -sS -H 'Content-Type: application/json' -d '{}' http://localhost:5000/predict
```

Airflow saves the raw candles, engineered features, and candidate for each run
in the pipeline volume. Candidates above `BTC_MAX_MAPE` fail validation. The
default limit is 15 percent. Airflow keeps approved versions in the registry
directory and calls Flask to confirm the active version. Set
`MODEL_RELOAD_TOKEN` in your local environment to override the Compose default.

## Compile the Kubeflow pipeline

```sh
python -m pip install -r kubeflow/requirements.txt
python -m kubeflow.btc_kfp_pipeline
```

Upload `kubeflow/btc_kfp_pipeline.yaml` to a Kubeflow Pipelines deployment
to run it there. The three containers pass raw data, engineered features,
and the validated model as tracked artifacts. The compiled file uses the
`part-c` image published by GitHub Actions. Set `BTC_COMPONENT_IMAGE`
before compiling if you need to use another image.
