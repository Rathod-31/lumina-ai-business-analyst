"""Prometheus metrics (Phase 6.10) + health checker (6.11)."""
from __future__ import annotations

from typing import Callable, Dict

from prometheus_client import Counter, Gauge, Histogram, generate_latest

API_REQUEST_TOTAL = Counter("api_request_total", "Total API requests", ["endpoint", "method"])
AGENT_EXECUTION_TIME = Histogram("agent_execution_time", "Agent execution seconds", ["agent"])
LLM_CALLS_TOTAL = Counter("llm_calls_total", "Total LLM calls", ["model"])
LLM_FALLBACK_TOTAL = Counter("llm_fallback_total", "LLM fallbacks", ["from_model"])
RAG_RETRIEVAL_TIME = Histogram("rag_retrieval_time", "RAG retrieval seconds")
SQL_SUCCESS_RATE = Gauge("sql_success_rate", "Rolling SQL success rate")
ACTIVE_SESSIONS = Gauge("active_sessions", "Active sessions")


def metrics_payload() -> bytes:
    return generate_latest()


class HealthChecker:
    def __init__(self, checks: Dict[str, Callable[[], bool]] | None = None) -> None:
        self.checks = checks or {}

    def run(self) -> Dict[str, bool]:
        out = {}
        for name, fn in self.checks.items():
            try:
                out[name] = bool(fn())
            except Exception:
                out[name] = False
        return out

    def healthy(self) -> bool:
        results = self.run()
        return all(results.values()) if results else True
