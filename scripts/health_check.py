"""Verify each infrastructure service is reachable and healthy.

Run AFTER `docker compose up -d <service>` (one at a time). Exits non-zero if
any checked service is unreachable, so it doubles as a CI/preflight gate.

    python scripts/health_check.py               # check all
    python scripts/health_check.py postgres redis  # check a subset

Uses only stdlib + optional clients so it can run before heavy deps install.
"""
from __future__ import annotations

import socket
import sys
import urllib.request
from typing import Callable, Dict


def _tcp(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ok(url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310
            return 200 <= r.status < 500
    except Exception:
        return False


CHECKS: Dict[str, Callable[[], bool]] = {
    "postgres":   lambda: _tcp("localhost", 5432),
    "redis":      lambda: _tcp("localhost", 6379),
    "qdrant":     lambda: _http_ok("http://localhost:6333/readyz") or _tcp("localhost", 6333),
    "chromadb":   lambda: _http_ok("http://localhost:8000/api/v1/heartbeat"),
    "ollama":     lambda: _http_ok("http://localhost:11434/api/tags"),
    "prometheus": lambda: _http_ok("http://localhost:9090/-/healthy"),
    "grafana":    lambda: _http_ok("http://localhost:3000/api/health"),
    "nginx":      lambda: _http_ok("http://localhost:80/health"),
}


def main(argv: list[str]) -> int:
    targets = argv or list(CHECKS)
    unknown = [t for t in targets if t not in CHECKS]
    if unknown:
        print(f"Unknown service(s): {unknown}. Known: {list(CHECKS)}")
        return 2

    failed = []
    for name in targets:
        ok = CHECKS[name]()
        print(f"  {'✅' if ok else '❌'} {name}")
        if not ok:
            failed.append(name)

    if failed:
        print(f"\nUNHEALTHY: {failed}")
        return 1
    print("\nALL HEALTHY ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
