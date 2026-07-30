"""Routing conditions for the workflow (Phase 5.12/5.14)."""
from __future__ import annotations

from graph.state import BusinessAnalystState

RISKY_TERMS = ("ssn", "salary", "pii", "personal data", "credit card", "password")


def route_after_planner(state: BusinessAnalystState) -> str:
    return state.get("route", "sql_only")


def needs_hitl(state: BusinessAnalystState) -> bool:
    q = state.get("question", "").lower()
    if any(t in q for t in RISKY_TERMS):
        state["hitl_flag"] = True
        state["hitl_reason"] = "potentially risky/ambiguous request"
        return True
    return False


def should_retry_sql(state: BusinessAnalystState, max_retries: int = 3) -> bool:
    return not state.get("sql_valid", False) and state.get("retries", 0) < max_retries
