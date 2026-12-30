"""Shared LangGraph state for the business-analyst workflow.

`BusinessAnalystState` is the single object that flows through every node
(Planner → SQL → Analytics → Viz → Report), accumulating results. Fields are
total=False so nodes can populate incrementally.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class BusinessAnalystState(TypedDict, total=False):
    # ---- input ----
    question: str
    session_id: str

    # ---- planning ----
    tool_plan: Dict[str, Any]
    usage: Dict[str, Any]
    plan: List[str]
    route: str
    answer_type: str
    route_reason: str
    semantic_similarity: float
    context_time: float
    context_used: bool
    pending_group: str
    document_owner: str
    named_document: bool
    has_documents: bool
    sql_question: str
    document_question: str

    # ---- SQL path ----
    sql: str
    sql_valid: bool
    results: List[Dict[str, Any]]

    # ---- RAG path ----
    docs: List[Dict[str, Any]]
    citations: List[Dict[str, Any]]

    # ---- analytics / output ----
    analysis: str
    charts: List[Dict[str, Any]]
    report: Dict[str, Any]

    # ---- conversation / memory ----
    messages: List[Dict[str, Any]]
    memory: Dict[str, Any]

    # ---- control / robustness ----
    errors: List[str]
    retries: int
    hitl_flag: bool
    hitl_reason: Optional[str]
    approval_id: Optional[str]
    verification: str
    execution_trace: List[Dict[str, Any]]
    corrected: bool
    retryable: bool
    parallel: bool

    # ---- observability ----
    trace_id: Optional[str]
    model_used: Optional[str]


# Canonical field set (used by tests and for state initialization).
STATE_FIELDS = (
    "question", "session_id",
    "plan", "route",
    "sql", "sql_valid", "results",
    "docs", "citations",
    "analysis", "charts", "report",
    "messages", "memory",
    "errors", "retries", "hitl_flag", "hitl_reason",
    "trace_id", "model_used",
)


def new_state(question: str, session_id: str = "default") -> BusinessAnalystState:
    """Create an initialized state with sensible empty defaults."""
    return BusinessAnalystState(
        question=question,
        session_id=session_id,
        plan=[],
        route="",
        sql="",
        sql_valid=False,
        results=[],
        docs=[],
        citations=[],
        analysis="",
        charts=[],
        report={},
        messages=[],
        memory={},
        errors=[],
        retries=0,
        hitl_flag=False,
        hitl_reason=None,
        trace_id=None,
        model_used=None,
    )
