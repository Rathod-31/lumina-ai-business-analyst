"""Load test (Phase 9.5) — run: locust -f tests/load_tests/locustfile.py --host http://localhost:8080"""
from locust import HttpUser, between, task


class AnalystUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        r = self.client.post("/api/auth/register",
                             json={"username": f"u{self.environment.runner.user_count}", "password": "pw"})
        self.token = r.json().get("access_token", "") if r.status_code == 200 else ""

    @task(3)
    def analyze(self):
        self.client.post("/api/analysis", json={"question": "total revenue by region"},
                         headers={"Authorization": f"Bearer {self.token}"})

    @task(1)
    def health(self):
        self.client.get("/health")
