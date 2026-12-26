"""Read-only load checks for an isolated service with seeded sales. See docs/TESTING.md."""
import math
import os
from urllib.parse import urlsplit

from locust import HttpUser, between, events, task
from locust.exception import StopUser


def valid_analysis(data):
    if not isinstance(data, dict) or data.get("route") != "sql_only" or data.get("verification") != "evidence_checked":
        return False
    rows = data.get("results")
    if not isinstance(rows, list) or not rows or data.get("row_count") != len(rows):
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            return False
        name, amount = row.get("region"), row.get("total_revenue")
        if not isinstance(name, str) or not name.strip() or name in seen:
            return False
        if type(amount) not in (float, int) or not math.isfinite(amount):
            return False
        seen.add(name)
    return True


@events.quitting.add_listener
def require_success(environment, **kwargs):
    stats = environment.stats
    analysis = stats.get("/api/analysis", "POST")
    if stats.total.num_failures or analysis.num_requests <= analysis.num_failures:
        environment.process_exit_code = 1


class AnalystUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        target = urlsplit(self.host)
        if target.scheme != "https" and not (
            target.scheme == "http" and target.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise RuntimeError("Use loopback HTTP or HTTPS for a dedicated test host")
        username, password = os.getenv("LUMINA_LOAD_USER"), os.getenv("LUMINA_LOAD_PASSWORD")
        if not username or not password:
            raise RuntimeError("Set LUMINA_LOAD_USER and LUMINA_LOAD_PASSWORD for a synthetic analyst")
        token = None
        with self.client.post("/api/auth/login", json={"username": username, "password": password},
                              catch_response=True, timeout=10, allow_redirects=False) as response:
            try:
                data = response.json()
            except ValueError:
                data = None
            if response.status_code == 200 and isinstance(data, dict):
                token = data.get("access_token")
            if not isinstance(token, str) or not token.strip():
                response.failure("Analyst login failed")
                token = None
        if not token:
            raise StopUser()
        self.headers = {"Authorization": "Bearer " + token}
        self.analyze()

    @task(3)
    def analyze(self):
        with self.client.post("/api/analysis", json={"question": "total revenue by region"},
                              headers=self.headers, catch_response=True, timeout=30,
                              allow_redirects=False) as response:
            try:
                ok = response.status_code == 200 and valid_analysis(response.json())
            except ValueError:
                ok = False
            if not ok:
                response.failure("Expected verified, nonempty regional revenue")
        if not ok:
            raise StopUser()

    @task(1)
    def health(self):
        self.client.get("/health", timeout=5, allow_redirects=False)
