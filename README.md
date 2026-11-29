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

## Deploy to Kubernetes with Minikube

These steps use Docker Desktop and Minikube. Run them from the repository root.

```sh
minikube start --driver=docker --cpus=4 --memory=6g --addons=ingress,metrics-server
minikube image build -t ghcr.io/zayniphobe/mlops-assignment-3:latest -f app/Dockerfile .
kubectl apply -f k8s/
kubectl rollout status deployment/btc-forecast
kubectl get pods,svc,hpa,ingress,pvc
```

| File | What it creates |
| --- | --- |
| `k8s/configmap-secret.yaml` | `MODEL_STAGE`, `LOG_LEVEL`, `PORT` and paths in a ConfigMap, and the reload token in a Secret. Both are loaded as environment variables. |
| `k8s/pvc.yaml` | A 1 GiB claim mounted at `/app/models` for retrained models and raw data. |
| `k8s/deployment.yaml` | Three replicas with `/health` liveness and readiness probes, 100m/128Mi requests and 500m/512Mi limits. |
| `k8s/service.yaml` | A ClusterIP service and a NodePort service on 30080, both port 80 to 5000. |
| `k8s/hpa.yaml` | Autoscaling from 2 to 8 replicas at 60 percent CPU. |
| `k8s/ingress.yaml` | NGINX routing for `btc-forecast.local`. |
| `k8s/retrain-cronjob.yaml` | Daily in-cluster retraining with the same steps as the Airflow DAG. |

Gunicorn reads `PORT`, `LOG_LEVEL` and `GUNICORN_WORKERS` from `app/gunicorn.conf.py`.
The deployment ships a demo reload token. Replace it with the command in
`k8s/configmap-secret.yaml` before sharing the cluster.

### Reach the API through the ingress

On Windows and macOS with the Docker driver, forward the ingress controller and send the host header.

```sh
kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 8081:80
curl -H 'Host: btc-forecast.local' http://127.0.0.1:8081/health
curl -H 'Host: btc-forecast.local' -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8081/predict
```

To use the hostname in a browser, run `minikube tunnel` as administrator and add
`127.0.0.1 btc-forecast.local` to your hosts file.

### Retrain inside the cluster

```sh
kubectl create job --from=cronjob/btc-forecast-retrain retrain-manual
kubectl logs -f job/retrain-manual
```

The job writes the approved model to the shared volume and calls `/reload`. Every replica reads the new version on its next request.

### Load test and autoscaling

```sh
kubectl create configmap locustfile --from-file=loadtest/locustfile.py
kubectl apply -f loadtest/locust-job.yaml
kubectl get hpa btc-forecast --watch
kubectl logs job/btc-forecast-load
```

### Self-healing

```sh
kubectl delete pod <pod-name>
kubectl get pods -l app=btc-forecast --watch
```

The deployment controller creates a replacement pod to restore the desired replica count.
