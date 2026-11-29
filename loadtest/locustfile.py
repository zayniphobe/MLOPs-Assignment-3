from locust import HttpUser, between, task


class ForecastUser(HttpUser):
    wait_time = between(0.01, 0.05)

    @task(4)
    def predict(self):
        self.client.post("/predict", json={"forecast_days": 30})

    @task(1)
    def health(self):
        self.client.get("/health")
