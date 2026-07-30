"""
api/routes/governance_routes.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 7 — Data Governance routes.

Endpoints:
  POST /api/governance/pii/scan       → Scan + mask PII in text
  GET  /api/governance/lineage        → Return full lineage DAG
  POST /api/governance/lineage/add    → Add a node to the lineage DAG
  POST /api/governance/rls/apply      → Apply Row-Level Security to SQL
  GET  /api/governance/audit          → Return audit log (last 100 events)

Backends:
  PIIProtector   — regex (+ optional Presidio fallback)
  LineageTracker — in-memory DAG singleton
  RowLevelSecurity — sqlglot-based SQL rewriter

Auth: Bearer token (Header-based, same pattern as all previous routes)
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Data Governance"])

# ─────────────────────────────────────────────────────────────────────────────
# Module-level singletons
# ─────────────────────────────────────────────────────────────────────────────

# LineageTracker — persists across requests until server restart
_LINEAGE: Optional[Any] = None

# Audit log — last 100 governance events
_AUDIT: Deque[Dict[str, Any]] = deque(maxlen=100)

# Event counter
_AUDIT_COUNTER = 0


def _get_lineage() -> Any:
    """Return or lazily initialise the LineageTracker singleton."""
    global _LINEAGE
    if _LINEAGE is None:
        try:
            from governance.lineage import LineageTracker
            _LINEAGE = LineageTracker()
            # Seed with representative data lineage for the Lumina pipeline
            _LINEAGE.add("raw_sales_db",      "source",    "SQLite business.sqlite3")
            _LINEAGE.add("sales_query",        "transform", "SELECT * FROM sales",
                         inputs=["raw_sales_db"])
            _LINEAGE.add("rfm_compute",        "transform", "RFMAnalyzer.compute()",
                         inputs=["sales_query"])
            _LINEAGE.add("rfm_scores",         "output",    "RFM segment scores",
                         inputs=["rfm_compute"])
            _LINEAGE.add("churn_features",     "transform", "ChurnPredictor.features()",
                         inputs=["sales_query"])
            _LINEAGE.add("churn_predictions",  "output",    "XGBoost churn probabilities",
                         inputs=["churn_features"])
            _LINEAGE.add("anomaly_series",     "transform", "Monthly revenue aggregation",
                         inputs=["sales_query"])
            _LINEAGE.add("anomaly_results",    "output",    "IsolationForest anomalies",
                         inputs=["anomaly_series"])
            _LINEAGE.add("forecast_input",     "transform", "Revenue time series",
                         inputs=["sales_query"])
            _LINEAGE.add("forecast_output",    "output",    "ARIMA/Prophet forecast",
                         inputs=["forecast_input"])
            _LINEAGE.add("knowledge_graph",    "output",    "In-memory entity graph",
                         inputs=["sales_query"])
        except ImportError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"LineageTracker module unavailable: {exc}",
            )
    return _LINEAGE


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _audit(event_type: str, user: str, detail: Dict[str, Any]) -> None:
    global _AUDIT_COUNTER
    _AUDIT_COUNTER += 1
    _AUDIT.append({
        "event_id":   _AUDIT_COUNTER,
        "timestamp":  _now_iso(),
        "event_type": event_type,
        "user":       user,
        **detail,
    })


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
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class PIIScanRequest(BaseModel):
    text: str = Field(
        description="Text to scan for PII.",
        min_length=1,
        max_length=10_000,
        examples=[
            "Contact john.doe@example.com or call +91-9876543210. "
            "SSN: 123-45-6789. Card: 4111 1111 1111 1111."
        ],
    )
    mask_char: str = Field(
        default="*",
        max_length=1,
        description="Character used to mask detected PII values.",
    )
    return_masked: bool = Field(
        default=True,
        description="Include masked text in response.",
    )


class LineageAddRequest(BaseModel):
    node_id: str = Field(
        description="Unique identifier for this lineage node.",
        min_length=1,
        max_length=120,
        examples=["my_transform_step"],
    )
    kind: Literal["source", "transform", "output"] = Field(
        description="Node type: source | transform | output.",
    )
    detail: str = Field(
        default="",
        max_length=500,
        description="Human-readable description of this step.",
        examples=["Custom aggregation on sales data"],
    )
    inputs: List[str] = Field(
        default_factory=list,
        description="List of node_ids that feed into this node.",
        examples=[["raw_sales_db", "sales_query"]],
    )


class RLSApplyRequest(BaseModel):
    sql: str = Field(
        description="SQL SELECT query to apply RLS to.",
        min_length=6,
        max_length=2000,
        examples=["SELECT * FROM sales"],
    )
    column: str = Field(
        default="region_id",
        description="Ownership column to filter on.",
        examples=["region_id"],
    )
    allowed_values: List[Any] = Field(
        description=(
            "Values the current user is allowed to see. "
            "Empty list → deny-all (1=0 predicate injected)."
        ),
        examples=[[1, 2, 3]],
    )
    dialect: str = Field(
        default="sqlite",
        description="SQL dialect for sqlglot parser (sqlite, postgres, mysql, etc.).",
        examples=["sqlite"],
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class PIIFoundItem(BaseModel):
    pii_type: str
    matches: List[str]
    count: int


class PIIScanResponse(BaseModel):
    has_pii: bool
    pii_types_found: List[str]
    total_matches: int
    findings: List[PIIFoundItem]
    masked_text: Optional[str] = Field(
        default=None,
        description="Text with PII masked (present when return_masked=True)",
    )
    original_length: int
    masked_length: Optional[int] = None


class LineageNodeItem(BaseModel):
    node_id: str
    kind: str
    detail: str
    inputs: List[str]


class LineageResponse(BaseModel):
    total_nodes: int
    nodes: Dict[str, LineageNodeItem]
    node_kinds: Dict[str, int] = Field(
        description="Count of nodes per kind (source/transform/output)"
    )


class LineageAddResponse(BaseModel):
    node_id: str
    kind: str
    detail: str
    inputs: List[str]
    total_nodes_after: int
    ancestors: List[str]


class RLSApplyResponse(BaseModel):
    original_sql: str
    rewritten_sql: str
    column: str
    allowed_values: List[Any]
    dialect: str
    deny_all: bool = Field(
        description="True when allowed_values was empty → 1=0 predicate injected"
    )


class AuditEntry(BaseModel):
    event_id: int
    timestamp: str
    event_type: str
    user: str


class AuditResponse(BaseModel):
    total_stored: int
    returned: int
    entries: List[Dict[str, Any]]


# ─────────────────────────────────────────────────────────────────────────────
# Chart builder — PII findings bar chart
# ─────────────────────────────────────────────────────────────────────────────
def _pii_chart(findings: List[PIIFoundItem]) -> Dict[str, Any]:
    """Lumina-styled horizontal bar chart — PII type counts."""
    labels = [f.pii_type for f in findings]
    values = [f.count for f in findings]
    colors = ["#E85A4F", "#A099D9", "#E5B15C", "#8AB4D6", "#6FB8B2"]
    bar_colors = [colors[i % len(colors)] for i in range(len(labels))]

    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": "PII Matches Found",
                "data": values,
                "backgroundColor": bar_colors,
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
                    "text": "PII Detection Results",
                    "color": "#A8B8C8",
                    "font": {"family": "Inter", "size": 14, "weight": "600"},
                },
                "tooltip": {
                    "backgroundColor": "#162C4A",
                    "titleColor": "#A8B8C8",
                    "bodyColor": "#F0F2E9",
                    "borderColor": "#E85A4F",
                    "borderWidth": 1,
                },
            },
            "scales": {
                "x": {
                    "title": {
                        "display": True,
                        "text": "Match Count",
                        "color": "#5A7A9A",
                    },
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                    "beginAtZero": True,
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


def _lineage_chart(nodes: Dict[str, LineageNodeItem]) -> Dict[str, Any]:
    """Lumina-styled scatter chart — lineage DAG nodes by kind."""
    kind_colors = {
        "source":    "#7FB08A",   # Green
        "transform": "#E5B15C",   # Gold
        "output":    "#8AB4D6",   # Blue
    }
    kind_groups: Dict[str, List[Dict[str, Any]]] = {
        "source": [], "transform": [], "output": []
    }
    kind_x = {"source": 0.0, "transform": 2.0, "output": 4.0}
    kind_counters: Dict[str, int] = {"source": 0, "transform": 0, "output": 0}

    for nid, node in nodes.items():
        k = node.kind if node.kind in kind_groups else "transform"
        y = float(kind_counters[k]) * 1.2
        kind_counters[k] += 1
        kind_groups[k].append({
            "x": kind_x[k],
            "y": y,
            "label": nid,
        })

    datasets = [
        {
            "label": kind.title(),
            "data": pts,
            "backgroundColor": kind_colors.get(kind, "#A8B8C8"),
            "pointRadius": 10,
            "pointHoverRadius": 14,
        }
        for kind, pts in kind_groups.items()
        if pts
    ]

    return {
        "type": "scatter",
        "data": {"datasets": datasets},
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {
                    "labels": {
                        "color": "#A8B8C8",
                        "font": {"family": "Inter", "size": 12},
                    }
                },
                "title": {
                    "display": True,
                    "text": f"Data Lineage DAG — {len(nodes)} nodes",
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
                "x": {"display": False},
                "y": {"display": False},
            },
        },
        "metadata": {
            "kinds": {k: v for k, v in kind_counters.items()},
            "color_map": kind_colors,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/pii/scan",
    summary="PII Scan & Mask",
    description=(
        "Scan text for Personally Identifiable Information using regex patterns "
        "(email, phone, SSN, credit card, Aadhaar). "
        "Returns detected PII types, match counts, and masked text.\n\n"
        "Patterns: email, phone, ssn, credit_card, aadhaar.\n\n"
        "All scan events are recorded to the audit log."
    ),
)
def pii_scan(
    body: PIIScanRequest,
    _user: str = Depends(_require_auth),
) -> Dict[str, Any]:
    try:
        from governance.pii import PIIProtector
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"PIIProtector module unavailable: {exc}",
        )

    try:
        protector = PIIProtector(mask_char=body.mask_char)
        result = protector.scan(body.text)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"PII scan failed: {exc}",
        )

    findings = [
        PIIFoundItem(
            pii_type=pii_type,
            matches=matches,
            count=len(matches),
        )
        for pii_type, matches in result.found.items()
    ]
    total_matches = sum(f.count for f in findings)

    # Audit
    _audit("pii_scan", _user, {
        "has_pii": result.has_pii,
        "pii_types": list(result.found.keys()),
        "total_matches": total_matches,
        "text_length": len(body.text),
    })

    chart = _pii_chart(findings) if findings else {}

    return {
        "has_pii": result.has_pii,
        "pii_types_found": list(result.found.keys()),
        "total_matches": total_matches,
        "findings": [f.model_dump() for f in findings],
        "masked_text": result.masked_text if body.return_masked else None,
        "original_length": len(body.text),
        "masked_length": len(result.masked_text) if body.return_masked else None,
        "chart": chart,
    }


@router.get(
    "/lineage",
    summary="Data Lineage DAG",
    description=(
        "Return the full data lineage DAG as a node dictionary. "
        "Pre-seeded with the Lumina analytics pipeline "
        "(raw_sales_db → rfm_scores, churn_predictions, anomaly_results, "
        "forecast_output, knowledge_graph). "
        "Add custom nodes via POST /api/governance/lineage/add."
    ),
)
def get_lineage(
    _user: str = Depends(_require_auth),
) -> Dict[str, Any]:
    tracker = _get_lineage()
    raw = tracker.to_dict()

    nodes = {
        nid: LineageNodeItem(
            node_id=nid,
            kind=v["kind"],
            detail=v["detail"],
            inputs=v["inputs"],
        )
        for nid, v in raw.items()
    }

    kind_counts: Dict[str, int] = {}
    for n in nodes.values():
        kind_counts[n.kind] = kind_counts.get(n.kind, 0) + 1

    chart = _lineage_chart(nodes)

    return {
        "total_nodes": len(nodes),
        "nodes": {nid: n.model_dump() for nid, n in nodes.items()},
        "node_kinds": kind_counts,
        "chart": chart,
    }


@router.post(
    "/lineage/add",
    summary="Add Lineage Node",
    description=(
        "Add a custom node to the lineage DAG. "
        "Specify node_id (unique), kind (source/transform/output), "
        "optional detail description, and input node IDs.\n\n"
        "The node is added to the module-level singleton and persists "
        "until server restart."
    ),
)
def add_lineage_node(
    body: LineageAddRequest,
    _user: str = Depends(_require_auth),
) -> Dict[str, Any]:
    tracker = _get_lineage()

    # Validate inputs exist in tracker (warn but don't reject)
    unknown_inputs = [
        inp for inp in body.inputs
        if inp not in tracker.nodes
    ]

    try:
        node = tracker.add(
            node_id=body.node_id,
            kind=body.kind,
            detail=body.detail,
            inputs=body.inputs,
        )
        ancestors = tracker.ancestors(body.node_id)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to add lineage node: {exc}",
        )

    _audit("lineage_add", _user, {
        "node_id": body.node_id,
        "kind": body.kind,
        "inputs": body.inputs,
    })

    return {
        "node_id": node.node_id,
        "kind": node.kind,
        "detail": node.detail,
        "inputs": node.inputs,
        "total_nodes_after": len(tracker.nodes),
        "ancestors": ancestors,
        "unknown_inputs_warning": (
            f"These input node_ids do not exist yet: {unknown_inputs}"
            if unknown_inputs else None
        ),
    }


@router.post(
    "/rls/apply",
    summary="Apply Row-Level Security",
    description=(
        "Rewrite a SQL SELECT query to inject a row-level security filter.\n\n"
        "Uses sqlglot to safely parse and rewrite SQL. "
        "The ownership column (default: region_id) is filtered to only "
        "allow the specified values.\n\n"
        "**Empty allowed_values** → deny-all (1=0 injected).\n\n"
        "**Requires sqlglot:** `pip install sqlglot`\n\n"
        "All RLS applications are recorded to the audit log."
    ),
)
def rls_apply(
    body: RLSApplyRequest,
    _user: str = Depends(_require_auth),
) -> Dict[str, Any]:
    try:
        from governance.rls import RowLevelSecurity
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"RLS module unavailable: {exc}",
        )

    try:
        import sqlglot  # noqa: F401
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="sqlglot is not installed. Run: pip install sqlglot",
        )

    try:
        rls = RowLevelSecurity(column=body.column, dialect=body.dialect)
        rewritten = rls.apply(
            sql=body.sql,
            allowed_values=body.allowed_values,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"RLS application failed: {exc}",
        )

    deny_all = len(body.allowed_values) == 0

    _audit("rls_apply", _user, {
        "column": body.column,
        "allowed_values": body.allowed_values,
        "deny_all": deny_all,
        "dialect": body.dialect,
    })

    return {
        "original_sql": body.sql,
        "rewritten_sql": rewritten,
        "column": body.column,
        "allowed_values": body.allowed_values,
        "dialect": body.dialect,
        "deny_all": deny_all,
    }


@router.get(
    "/audit",
    summary="Governance Audit Log",
    description=(
        "Return the last N governance events (in-memory, max 100, "
        "cleared on server restart).\n\n"
        "Events recorded: pii_scan, lineage_add, rls_apply.\n\n"
        "Use limit query param to control how many entries are returned."
    ),
)
def audit_log(
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Number of most-recent audit entries to return.",
    ),
    event_type: Optional[str] = Query(
        default=None,
        description="Filter by event_type (pii_scan, lineage_add, rls_apply).",
    ),
    _user: str = Depends(_require_auth),
) -> Dict[str, Any]:
    entries = list(_AUDIT)

    if event_type:
        entries = [e for e in entries if e.get("event_type") == event_type]

    entries = entries[-limit:]

    return {
        "total_stored": len(_AUDIT),
        "returned": len(entries),
        "filter_event_type": event_type,
        "entries": entries,
    }

