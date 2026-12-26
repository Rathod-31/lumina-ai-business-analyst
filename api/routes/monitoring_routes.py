"""
api/routes/monitoring_routes.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 10 — Monitoring & Observability routes.

Endpoints:
  GET /api/monitoring/metrics   → Raw Prometheus metrics payload
  GET /api/monitoring/health    → System health checks (DB, LLM, graph, etc.)
  GET /api/monitoring/tracing   → Tracing backend status (LangSmith + OTel)
  GET /api/monitoring/costs     → LLM cost + token summary
  GET /api/monitoring/agents    → Agent/route execution summary

Auth: Bearer token (Header-based, same pattern as all previous routes)
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Monitoring"])

# ─────────────────────────────────────────────────────────────────────────────
# Database path
# ─────────────────────────────────────────────────────────────────────────────
from config.settings import settings as _runtime_settings
_DB_PATH = _runtime_settings.business_path


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency (identical pattern to all previous routes)
# ─────────────────────────────────────────────────────────────────────────────
def _require_auth(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1]
    username = decode_token(token)
    if not username:
        raise HTTPException(
            status_code=401,
            detail="invalid or expired token",
        )
    return username


# ─────────────────────────────────────────────────────────────────────────────
# Health check functions (injectable into HealthChecker)
# ─────────────────────────────────────────────────────────────────────────────
def _check_database() -> bool:
    """SQLite DB file exists and is queryable."""
    if not _DB_PATH.exists():
        return False
    try:
        with sqlite3.connect(str(_DB_PATH)) as conn:
            conn.execute("SELECT COUNT(*) FROM sales").fetchone()
        return True
    except Exception:
        return False


def _check_ollama() -> bool:
    """Ollama local API reachable on default port."""
    try:
        import requests
        r = requests.get("http://localhost:11434/api/tags", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def _check_groq() -> bool:
    """Groq API key is configured."""
    import os
    return bool(os.environ.get("GROQ_API_KEY"))


def _check_gemini() -> bool:
    """Gemini API key is configured."""
    import os
    return bool(os.environ.get("GEMINI_API_KEY"))


def _check_sarvam() -> bool:
    """Sarvam API key is configured."""
    import os
    return bool(os.environ.get("SARVAM_API_KEY"))


def _check_knowledge_graph() -> bool:
    """Knowledge graph has been built (module-level singleton exists)."""
    try:
        from api.routes.graph import _GRAPH
        return _GRAPH is not None
    except Exception:
        return False


def _check_mcp_registry() -> bool:
    """MCP tool registry has been initialised."""
    try:
        from api.routes.mcp_routes import _REGISTRY
        return _REGISTRY is not None
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Lumina Chart builder — health status
# ─────────────────────────────────────────────────────────────────────────────
def _health_chart(results: Dict[str, bool]) -> Dict[str, Any]:
    """Horizontal bar chart — 1 = healthy (green), 0 = unhealthy (red)."""
    labels = list(results.keys())
    values = [1 if v else 0 for v in results.values()]
    colors = ["#7FB08A" if v else "#E85A4F" for v in results.values()]

    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": "Health Status",
                "data": values,
                "backgroundColor": colors,
                "borderColor": "#0E2038",
                "borderWidth": 1,
                "borderRadius": 4,
            }],
        },
        "options": {
            "indexAxis": "y",
            "responsive": True,
            "plugins": {
                "legend": {"display": False},
                "title": {
                    "display": True,
                    "text": "System Health Dashboard",
                    "color": "#A8B8C8",
                    "font": {"family": "Inter", "size": 14, "weight": "600"},
                },
                "tooltip": {
                    "backgroundColor": "#162C4A",
                    "titleColor": "#A8B8C8",
                    "bodyColor": "#F0F2E9",
                    "borderColor": "#8AB4D6",
                    "borderWidth": 1,
                },
            },
            "scales": {
                "x": {
                    "min": 0,
                    "max": 1,
                    "ticks": {
                        "callback": "healthy/unhealthy",
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
                "y": {
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "Inter", "size": 12},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
            },
        },
    }


def _cost_chart(by_model: Dict[str, float], tokens: Dict[str, int]) -> Dict[str, Any]:
    """Lumina bar + line — cost and token usage per model."""
    models = list(by_model.keys()) if by_model else ["no data"]
    costs  = [round(by_model.get(m, 0.0), 6) for m in models]
    toks   = [tokens.get(m, 0) for m in models]
    colors = ["#8AB4D6", "#E5B15C", "#6FB8B2", "#A099D9", "#7FB08A"]

    return {
        "type": "bar",
        "data": {
            "labels": models,
            "datasets": [
                {
                    "label": "Cost (USD)",
                    "data": costs,
                    "backgroundColor": [colors[i % len(colors)] for i in range(len(models))],
                    "borderColor": "#0E2038",
                    "borderWidth": 1,
                    "borderRadius": 4,
                    "yAxisID": "y",
                },
                {
                    "label": "Tokens Used",
                    "data": toks,
                    "type": "line",
                    "borderColor": "#E5B15C",
                    "backgroundColor": "rgba(229,177,92,0.15)",
                    "pointBackgroundColor": "#E5B15C",
                    "pointRadius": 5,
                    "borderWidth": 2,
                    "fill": False,
                    "yAxisID": "y1",
                },
            ],
        },
        "options": {
            "responsive": True,
            "interaction": {"mode": "index", "intersect": False},
            "plugins": {
                "legend": {
                    "labels": {
                        "color": "#A8B8C8",
                        "font": {"family": "Inter", "size": 12},
                    }
                },
                "title": {
                    "display": True,
                    "text": "LLM Cost & Token Usage",
                    "color": "#A8B8C8",
                    "font": {"family": "Inter", "size": 14, "weight": "600"},
                },
                "tooltip": {
                    "backgroundColor": "#162C4A",
                    "titleColor": "#A8B8C8",
                    "bodyColor": "#F0F2E9",
                    "borderColor": "#8AB4D6",
                    "borderWidth": 1,
                },
            },
            "scales": {
                "x": {
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 10},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
                "y": {
                    "type": "linear",
                    "position": "left",
                    "title": {"display": True, "text": "Cost (USD)", "color": "#5A7A9A"},
                    "ticks": {"color": "#5A7A9A", "font": {"family": "JetBrains Mono", "size": 11}},
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                    "beginAtZero": True,
                },
                "y1": {
                    "type": "linear",
                    "position": "right",
                    "title": {"display": True, "text": "Tokens", "color": "#5A7A9A"},
                    "ticks": {"color": "#5A7A9A", "font": {"family": "JetBrains Mono", "size": 11}},
                    "grid": {"drawOnChartArea": False},
                    "beginAtZero": True,
                },
            },
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class HealthCheckItem(BaseModel):
    component: str
    healthy: bool
    description: str


class HealthResponse(BaseModel):
    overall_healthy: bool
    healthy_count: int
    total_checks: int
    checks: List[HealthCheckItem]
    chart: Dict[str, Any]


class TracingResponse(BaseModel):
    configured: bool
    langsmith_enabled: bool
    langsmith_project: Optional[str]
    otel_enabled: bool
    otel_endpoint: str


class CostSummary(BaseModel):
    total_usd: float
    by_model: Dict[str, float]
    tokens: Dict[str, int]
    chart: Dict[str, Any]


class AgentStat(BaseModel):
    route: str
    description: str
    registered: bool


class AgentsResponse(BaseModel):
    total_routes: int
    route_groups: Dict[str, List[str]]
    registered_tools: int
    graph_built: bool
    llm_chain_length: int


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/metrics",
    summary="Prometheus Metrics",
    description=(
        "Return raw Prometheus metrics in text/plain format.\n\n"
        "Counters: api_request_total, llm_calls_total, llm_fallback_total.\n\n"
        "Histograms: agent_execution_time, rag_retrieval_time.\n\n"
        "Gauges: sql_success_rate, active_sessions.\n\n"
        "Compatible with Prometheus scraping and Grafana dashboards."
    ),
    response_class=Response,
)
def prometheus_metrics(
    _user: str = Depends(_require_auth),
) -> Response:
    try:
        from monitoring.metrics import metrics_payload
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Prometheus metrics unavailable: {exc}",
        )

    try:
        payload = metrics_payload()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate metrics: {exc}",
        )

    return Response(
        content=payload,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="System Health Checks",
    description=(
        "Run health checks on all system components and return pass/fail status.\n\n"
        "**Checks:**\n"
        "- `database` — SQLite queryable\n"
        "- `ollama` — Ollama API reachable on localhost:11434\n"
        "- `groq` — GROQ_API_KEY configured\n"
        "- `gemini` — GEMINI_API_KEY configured\n"
        "- `sarvam` — SARVAM_API_KEY configured\n"
        "- `knowledge_graph` — graph built via POST /api/graph/build\n"
        "- `mcp_registry` — MCP tools registered\n\n"
        "Includes Chart.js horizontal bar config (green=healthy, red=unhealthy)."
    ),
)
def health_check(
    _user: str = Depends(_require_auth),
) -> HealthResponse:
    try:
        from monitoring.metrics import HealthChecker
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"HealthChecker unavailable: {exc}",
        )

    _DESCRIPTIONS = {
        "database":        "SQLite business.sqlite3 queryable",
        "ollama":          "Ollama local LLM reachable on :11434",
        "groq":            "GROQ_API_KEY environment variable set",
        "gemini":          "GEMINI_API_KEY environment variable set",
        "sarvam":          "SARVAM_API_KEY environment variable set",
        "knowledge_graph": "Knowledge graph built (POST /api/graph/build)",
        "mcp_registry":    "MCP tool registry initialised",
    }

    checker = HealthChecker(checks={
        "database":        _check_database,
        "ollama":          _check_ollama,
        "groq":            _check_groq,
        "gemini":          _check_gemini,
        "sarvam":          _check_sarvam,
        "knowledge_graph": _check_knowledge_graph,
        "mcp_registry":    _check_mcp_registry,
    })

    results = checker.run()
    overall = checker.healthy()

    checks = [
        HealthCheckItem(
            component=name,
            healthy=ok,
            description=_DESCRIPTIONS.get(name, name),
        )
        for name, ok in results.items()
    ]

    healthy_count = sum(1 for c in checks if c.healthy)
    chart = _health_chart(results)

    return HealthResponse(
        overall_healthy=overall,
        healthy_count=healthy_count,
        total_checks=len(checks),
        checks=checks,
        chart=chart,
    )


@router.get(
    "/tracing",
    response_model=TracingResponse,
    summary="Tracing Backend Status",
    description=(
        "Report which observability backends are active.\n\n"
        "**LangSmith:** enabled when LANGSMITH_API_KEY + LANGSMITH_TRACING "
        "env vars are set. Automatically traces all LangChain/LangGraph calls.\n\n"
        "**OpenTelemetry:** enabled when OTEL_EXPORTER_OTLP_ENDPOINT is reachable. "
        "Falls back to no-op tracer when SDK/collector is absent.\n\n"
        "Does NOT make a live tracing API call — reads internal state only."
    ),
)
def tracing_status(
    _user: str = Depends(_require_auth),
) -> TracingResponse:
    try:
        from monitoring.tracing import setup_tracing, status as tracing_status_fn
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Tracing module unavailable: {exc}",
        )

    try:
        setup_tracing()
        state = tracing_status_fn()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Tracing status check failed: {exc}",
        )

    return TracingResponse(
        configured=True,
        langsmith_enabled=state.get("langsmith_enabled", False),
        langsmith_project=state.get("langsmith_project"),
        otel_enabled=state.get("otel_enabled", False),
        otel_endpoint=state.get("otel_endpoint", ""),
    )


@router.get(
    "/costs",
    response_model=CostSummary,
    summary="LLM Cost Summary",
    description=(
        "Return cumulative LLM token spend and USD cost since server start.\n\n"
        "Same data as GET /api/llm/costs but surfaced under /monitoring "
        "for dashboard aggregation.\n\n"
        "Costs are recorded each time POST /api/llm/chat is called."
    ),
)
def monitoring_costs(
    _user: str = Depends(_require_auth),
) -> CostSummary:
    try:
        from monitoring.cost_tracker import CostTracker
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"CostTracker unavailable: {exc}",
        )

    # Reuse the singleton from llm_routes if already created
    try:
        from api.routes.llm_routes import _get_cost_tracker
        tracker = _get_cost_tracker()
    except Exception:
        tracker = CostTracker()

    report   = tracker.report()
    by_model = report.get("by_model", {})
    tokens   = report.get("tokens", {})
    total    = report.get("total_usd", 0.0)
    chart    = _cost_chart(by_model, tokens)

    return CostSummary(
        total_usd=total,
        by_model=by_model,
        tokens=tokens,
        chart=chart,
    )


@router.get(
    "/agents",
    response_model=AgentsResponse,
    summary="Agent & Route Summary",
    description=(
        "Return a summary of all registered API route groups, "
        "MCP tool count, graph build status, and LLM chain length.\n\n"
        "Useful as a dashboard overview of what is active in the current "
        "server instance."
    ),
)
def agents_summary(
    _user: str = Depends(_require_auth),
) -> AgentsResponse:
    # ── Collect route groups from FastAPI app ────────────────────────────────
    try:
        from api.main import create_app
        app = create_app()
        route_groups: Dict[str, List[str]] = {}
        for route in app.routes:
            if hasattr(route, "tags") and route.tags:
                tag = route.tags[0]
                path = getattr(route, "path", "")
                route_groups.setdefault(tag, []).append(path)
    except Exception:
        route_groups = {}

    total_routes = sum(len(v) for v in route_groups.values())

    # ── MCP tools registered ─────────────────────────────────────────────────
    registered_tools = 0
    try:
        from api.routes.mcp_routes import _REGISTRY
        if _REGISTRY is not None:
            registered_tools = len(_REGISTRY.list_tools())
    except Exception:
        pass

    # ── Knowledge graph built ────────────────────────────────────────────────
    graph_built = False
    try:
        from api.routes.graph import _GRAPH
        graph_built = _GRAPH is not None
    except Exception:
        pass

    # ── LLM chain length ─────────────────────────────────────────────────────
    llm_chain_length = 0
    try:
        from api.routes.llm_routes import _build_chain
        clients, _ = _build_chain()
        llm_chain_length = len(clients)
    except Exception:
        pass

    return AgentsResponse(
        total_routes=total_routes,
        route_groups=route_groups,
        registered_tools=registered_tools,
        graph_built=graph_built,
        llm_chain_length=llm_chain_length,
    )

