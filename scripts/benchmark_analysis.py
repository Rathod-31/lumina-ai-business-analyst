"""Run a bounded Linux loopback benchmark against a disposable Lumina worker."""
import argparse
import json
import math
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from decimal import Decimal
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]
LEVELS = (1, 4, 8)
REQUESTS = 48
QUESTIONS = {
    "regional": "Show total revenue by region",
    "workflow": "Find the highest revenue region, count its orders and show its units sold",
}


MIXED = {**QUESTIONS, "document": "What is the budget in plan.txt?",
         "hybrid": "Show revenue by region and find budget in plan.txt"}
MIXED_LEVELS = (1, 4, 8, 16, 4)
MIXED_REQUESTS = 128


def passage(user):
    return f"West budget INR {8100 + user}."


PRIVATE_TEXTS = tuple(passage(i) for i in range(max(MIXED_LEVELS)))


def check_answer(data, kind, expected, owner):
    if owner is not None:
        payload = json.dumps(data, default=str)
        if any(text in payload and text != owner[1] for text in PRIVATE_TEXTS):
            return False
    if kind in QUESTIONS:
        return not data.get("citations") and valid(data, kind, expected)
    if kind not in ("document", "hybrid") or data.get("verification") != "evidence_checked":
        return False
    hits = data.get("citations", [])
    if len(hits) != 1 or data.get("usage", {}).get("model_calls") != 0:
        return False
    hit = hits[0]
    if (hit.get("doc_id"), hit.get("source"), hit.get("page"), hit.get("chunk")) != (
            owner[0], "plan.txt", 1, owner[1]):
        return False
    excerpt = f"[1] plan.txt (p. 1) — {owner[1]}"
    if kind == "document":
        return (data.get("route") == "rag_only" and data.get("grounded") is True
                and data.get("answer") == data.get("analysis") == excerpt and not data.get("results"))
    totals, separator, document = data.get("analysis", "").partition("**From your documents**")
    return (data.get("route") == "both" and bool(totals.strip()) and bool(separator)
            and document.strip() == excerpt
            and regional_rows(data, expected[0]))


def regional_rows(data, revenue):
    rows = data.get("results")
    return isinstance(rows, list) and data.get("row_count") == len(rows) == len(revenue) and {
        row["region"]: Decimal(str(row["total_revenue"])) for row in rows
    } == revenue


def expected_rows(path):
    revenue = defaultdict(Decimal)
    orders, units = Counter(), Counter()
    with closing(sqlite3.connect(path)) as db:
        for region, value, quantity in db.execute(
            "SELECT r.name,s.revenue,s.quantity FROM sales s JOIN regions r ON r.id=s.region_id"
        ):
            revenue[region] += Decimal(str(value))
            orders[region] += 1
            units[region] += quantity
    leader = max(revenue, key=revenue.get)
    return revenue, leader, orders[leader], units[leader]


def valid(data, kind, expected):
    revenue, leader, orders, units = expected
    if not isinstance(data, dict) or data.get("verification") != "evidence_checked" or data.get("route") != "sql_only":
        return False
    rows = data.get("results")
    if not isinstance(rows, list) or data.get("row_count") != len(rows):
        return False
    if data.get("usage", {}).get("model_calls") != 0:
        return False
    if kind == "regional":
        return regional_rows(data, revenue)
    return (rows == [{"total_units": units}]
            and f"{leader} ({revenue[leader]:,.2f})" in data["analysis"]
            and f"{orders:,}" in data["analysis"].splitlines()
            and data["tool_plan"]["outcomes"] == {
                "rank_regions": "verified", "count_orders": "verified", "sum_units": "verified"})


def resources(pid):
    proc = Path("/proc") / str(pid)
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    cpu = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    status = (proc / "status").read_text().splitlines()
    rss = next(int(line.split()[1]) for line in status if line.startswith("VmRSS:"))
    return cpu, rss, len(list((proc / "fd").iterdir()))


def run_batch(pid, clients, kind, expected, owners=None):
    workers = len(clients)
    barrier = threading.Barrier(workers)

    mixed = kind == "mixed"
    count = MIXED_REQUESTS if mixed else REQUESTS
    kinds = tuple(MIXED) if mixed else (kind,)
    if count % workers or (mixed and not owners):
        raise ValueError("Invalid batch configuration")

    def worker(index, client):
        samples = []
        barrier.wait(timeout=10)
        for i in range(count // workers):
            query = kinds[(i + index) % len(kinds)]
            payload = {"question": MIXED[query]}
            if mixed:
                payload["session_id"] = "review-" + query
            start = time.perf_counter()
            try:
                response = client.post("/api/analysis", json=payload)
                elapsed = time.perf_counter() - start
                status = str(response.status_code)
                if status == "200":
                    try:
                        if not check_answer(response.json(), query, expected, owners[index] if mixed else None):
                            status = "wrong_result"
                    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
                        status = "malformed_result"
            except httpx.HTTPError as exc:
                elapsed = time.perf_counter() - start
                status = type(exc).__name__
            samples.append((status, elapsed * 1000, query))
        return time.perf_counter(), samples

    cpu, rss, fds = resources(pid)
    peak = rss
    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = time.perf_counter()
        pending = [pool.submit(worker, i, client) for i, client in enumerate(clients)]
        while not all(job.done() for job in pending):
            peak = max(peak, resources(pid)[1])
            time.sleep(.025)
        batches = [job.result() for job in pending]
    duration = max(end for end, _ in batches) - start
    samples = [item for _, batch in batches for item in batch]
    end_cpu, end_rss, end_fds = resources(pid)
    times = sorted(ms for _, ms, _ in samples)
    statuses = Counter(status for status, _, _ in samples)
    print(json.dumps(dict(query=kind, users=workers, statuses=statuses,
                          by_query={q: dict(Counter(status for status, _, name in samples if name == q))
                                    for q in kinds},
                          p99_ms=round(times[math.ceil(len(times) * .99)-1], 2),
                          rps=round(len(times) / duration, 2),
                          p50_ms=round(times[math.ceil(len(times) * .5)-1], 2),
                          p95_ms=round(times[math.ceil(len(times) * .95)-1], 2),
                          cpu_cores=round((end_cpu-cpu) / duration, 2),
                          rss_mib=[round(x/1024, 1) for x in (rss, max(peak, end_rss), end_rss)],
                          fds=[fds, end_fds])), flush=True)
    return statuses["200"] == count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mixed", action="store_true", help="Include private document and hybrid requests")
    mixed = parser.parse_args().mixed
    levels = MIXED_LEVELS if mixed else LEVELS
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        for folder in ("agents analytics api config database governance graph integrations llm memory "
                       "monitoring rag reports sample_data tools visualization").split():
            shutil.copytree(ROOT / folder, root / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "*.sqlite*", "*.db*", ".env*"))
        db = root / "sales.sqlite3"
        env = dict(PATH=os.environ["PATH"], HOME=tmp, APP_ENV="production", DEBUG="false",
                   JWT_SECRET=secrets.token_hex(32), SQLITE_URL=f"sqlite:///{db}",
                   LUMINA_STORAGE_DIR=str(root / "storage"), API_RATE_LIMIT_PER_MIN="1000",
                   AUTH_RATE_LIMIT_PER_MIN=str(max(10, max(levels))),
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="2",
                   OPENBLAS_NUM_THREADS="1", OLLAMA_BASE_URL="http://127.0.0.1:1",
                   ANONYMIZED_TELEMETRY="False")
        password = secrets.token_hex(24)
        setup = """
import sys
from api.access import provision
from sample_data.generate import generate
generate()
password = sys.stdin.read()
for n in range(int(sys.argv[1])):
    provision(f'bench{n}', 'analyst', password)
"""
        subprocess.run([sys.executable, "-c", setup, str(max(levels))], cwd=root, env=env,
                       input=password, text=True, check=True)
        expected = expected_rows(db)
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app",
                                   "--fd", str(sock.fileno()), "--workers", "1", "--log-level", "warning"],
                                  pass_fds=(sock.fileno(),), cwd=root, env=env, stdout=subprocess.DEVNULL)
        try:
            with ExitStack() as connections:
                clients = [connections.enter_context(httpx.Client(base_url=url, trust_env=False, timeout=30))
                           for _ in range(max(levels))]
                for _ in range(240):
                    if server.poll() is not None:
                        raise RuntimeError("Worker exited during startup")
                    try:
                        ready = clients[0].get("/ready").raise_for_status().json()
                        break
                    except httpx.ConnectError:
                        time.sleep(.25)
                else:
                    raise RuntimeError("Worker startup timed out")
                print(json.dumps(ready), flush=True)
                if not ready["components"]["business_data"]:
                    raise RuntimeError("Missing synthetic data")
                owners = []
                for n, client in enumerate(clients):
                    login = client.post("/api/auth/login", json={"username": f"bench{n}", "password": password})
                    token = login.raise_for_status().json()["access_token"]
                    client.headers["Authorization"] = "Bearer " + token
                    if mixed:
                        text = passage(n)
                        upload = client.post("/api/documents", files={"file": ("plan.txt", text.encode())})
                        doc = upload.raise_for_status().json()
                        if not doc["indexed"]:
                            raise RuntimeError("Synthetic upload was not indexed")
                        owners.append((doc["id"], text))
                for kind, question in (MIXED if mixed else QUESTIONS).items():
                    reply = clients[0].post("/api/analysis", json={"question": question})
                    if not check_answer(reply.raise_for_status().json(), kind, expected, owners[0] if mixed else None):
                        raise RuntimeError(f"Warm-up validation failed for {kind}")
                passed = True
                for users in levels:
                    for kind in (("mixed",) if mixed else QUESTIONS):
                        passed &= run_batch(server.pid, clients[:users], kind, expected, owners)
                if not passed:
                    raise SystemExit("One or more responses failed validation")
            time.sleep(1)
            _, idle_rss, idle_fds = resources(server.pid)
            print(json.dumps(dict(idle_rss_mib=round(idle_rss / 1024, 1), idle_fds=idle_fds)))
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
