"""
api/routes/anomaly.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 3 — Anomaly Detection routes.

Endpoints:
  POST /api/anomaly/detect    → Detect anomalies in a revenue time series
  GET  /api/anomaly/history   → Last N detections (in-memory, cleared on restart)

Detector: AnomalyDetector with FallbackExecutor:
  isolation_forest (sklearn) → zscore → iqr
  First method that succeeds wins. Trail recorded in response.

Auth: Bearer token (Header-based, same pattern as forecasting.py)
Data: Reads monthly revenue from sample_data/business.sqlite3.
      Also accepts a custom series via request body.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import sqlite3
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Anomaly Detection"])

# ─────────────────────────────────────────────────────────────────────────────
# Database path
# ─────────────────────────────────────────────────────────────────────────────
from config.settings import settings as _runtime_settings
_DB_PATH = _runtime_settings.business_path

# ─────────────────────────────────────────────────────────────────────────────
# In-memory history (last 50 detections, cleared on restart)
# ─────────────────────────────────────────────────────────────────────────────
_HISTORY: Deque[Dict[str, Any]] = deque(maxlen=50)


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency (identical pattern to forecasting.py + customer.py)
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
# Data helpers
# ─────────────────────────────────────────────────────────────────────────────
def _load_monthly_revenue() -> tuple[List[str], List[float]]:
    """
    Aggregate sales.revenue by month (YYYY-MM) from SQLite.
    Returns (labels, values) sorted chronologically.
    """
    if not _DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Database not found at {_DB_PATH}",
        )
    with sqlite3.connect(str(_DB_PATH)) as conn:
        rows = conn.execute(
            """
            SELECT strftime('%Y-%m', sale_date) AS month,
                   SUM(revenue)                AS total
            FROM   sales
            GROUP  BY month
            ORDER  BY month
            """
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="No sales data found.")
    labels = [r[0] for r in rows]
    values = [float(r[1]) for r in rows]
    return labels, values


def _load_daily_revenue() -> tuple[List[str], List[float]]:
    """
    Aggregate sales.revenue by day (YYYY-MM-DD) from SQLite.
    Returns (labels, values) sorted chronologically.
    """
    if not _DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Database not found at {_DB_PATH}",
        )
    with sqlite3.connect(str(_DB_PATH)) as conn:
        rows = conn.execute(
            """
            SELECT sale_date        AS day,
                   SUM(revenue)     AS total
            FROM   sales
            GROUP  BY sale_date
            ORDER  BY sale_date
            """
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="No sales data found.")
    labels = [r[0] for r in rows]
    values = [float(r[1]) for r in rows]
    return labels, values


# ─────────────────────────────────────────────────────────────────────────────
# Lumina Chart.js builders
# ─────────────────────────────────────────────────────────────────────────────
def _anomaly_chart(
    labels: List[str],
    values: List[float],
    anomaly_indices: List[int],
    method: str,
    granularity: str,
) -> Dict[str, Any]:
    """
    Line chart: full revenue series in blue, anomaly points overlaid in red.
    """
    # Anomaly overlay — None for normal points, value for anomaly points
    anomaly_overlay: List[Optional[float]] = [None] * len(values)
    for idx in anomaly_indices:
        if 0 <= idx < len(values):
            anomaly_overlay[idx] = values[idx]

    return {
        "type": "line",
        "data": {
            "labels": labels,
            "datasets": [
                {
                    "label": f"Revenue ({granularity})",
                    "data": values,
                    "borderColor": "#8AB4D6",
                    "backgroundColor": "rgba(138,180,214,0.08)",
                    "pointBackgroundColor": "#8AB4D6",
                    "pointRadius": 3,
                    "pointHoverRadius": 6,
                    "borderWidth": 2,
                    "fill": True,
                    "tension": 0.3,
                    "order": 2,
                },
                {
                    "label": "Anomaly",
                    "data": anomaly_overlay,
                    "borderColor": "#E85A4F",
                    "backgroundColor": "#E85A4F",
                    "pointBackgroundColor": "#E85A4F",
                    "pointBorderColor": "#F0F2E9",
                    "pointRadius": 8,
                    "pointHoverRadius": 10,
                    "pointBorderWidth": 2,
                    "borderWidth": 0,
                    "showLine": False,
                    "order": 1,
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
                    "text": (
                        f"Anomaly Detection — {granularity.title()} Revenue "
                        f"[method: {method}]"
                    ),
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
                        "maxRotation": 45,
                        "autoSkip": True,
                        "maxTicksLimit": 24,
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
                "y": {
                    "title": {
                        "display": True,
                        "text": "Revenue (USD)",
                        "color": "#5A7A9A",
                        "font": {"family": "Inter"},
                    },
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                    "beginAtZero": False,
                },
            },
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class DetectRequest(BaseModel):
    granularity: Literal["monthly", "daily"] = Field(
        default="monthly",
        description=(
            "Time granularity for the revenue series pulled from the database. "
            "Ignored when custom_series is supplied."
        ),
    )
    custom_series: Optional[List[float]] = Field(
        default=None,
        description=(
            "Optional custom numeric series to analyse instead of the DB revenue "
            "series. When provided, granularity and custom_labels must also be "
            "set consistently."
        ),
        examples=[[12000, 13500, 11800, 95000, 12200, 13100]],
    )
    custom_labels: Optional[List[str]] = Field(
        default=None,
        description=(
            "Labels for custom_series (must be same length). "
            "Defaults to 0-based index strings when omitted."
        ),
        examples=[["Jan", "Feb", "Mar", "Apr", "May", "Jun"]],
    )
    zscore_threshold: float = Field(
        default=2.0,
        ge=0.5,
        le=5.0,
        description="Z-score threshold used when the zscore fallback runs.",
    )
    iqr_k: float = Field(
        default=1.5,
        ge=0.5,
        le=4.0,
        description="IQR multiplier used when the IQR fallback runs.",
    )
    contamination: float = Field(
        default=0.1,
        ge=0.01,
        le=0.49,
        description=(
            "Expected proportion of anomalies for IsolationForest. "
            "Ignored when IsolationForest is unavailable."
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class AnomalyPoint(BaseModel):
    index: int   = Field(description="Position in the series (0-based)")
    label: str   = Field(description="Time label at this position")
    value: float = Field(description="Revenue value at this position")
    score: float = Field(description="Anomaly score (higher = more anomalous)")


class DetectResponse(BaseModel):
    granularity: str
    series_length: int
    method_used: str      = Field(description="Which detector succeeded")
    method_trail: List[str] = Field(
        description="Full fallback trail e.g. ['isolation_forest:ok'] or "
                    "['isolation_forest:ImportError', 'zscore:ok']"
    )
    anomaly_count: int
    anomalies: List[AnomalyPoint]
    series_labels: List[str]
    series_values: List[float]
    chart: Dict[str, Any] = Field(
        description="Chart.js line config — full series with anomalies overlaid"
    )


class HistoryEntry(BaseModel):
    detection_id: int
    timestamp: str
    granularity: str
    series_length: int
    method_used: str
    anomaly_count: int
    requested_by: str


class HistoryResponse(BaseModel):
    total_stored: int
    entries: List[HistoryEntry]


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/detect",
    response_model=DetectResponse,
    summary="Detect Anomalies",
    description=(
        "Run anomaly detection on the revenue time series from the database "
        "(monthly or daily granularity), or on a custom numeric series.\n\n"
        "**Fallback order:** IsolationForest (sklearn) → Z-score → IQR. "
        "The first method that succeeds is used; the full trial trail is "
        "returned in `method_trail`.\n\n"
        "Results are appended to the in-memory history (GET /api/anomaly/history)."
    ),
)
def detect_anomalies(
    body: DetectRequest,
    _user: str = Depends(_require_auth),
) -> DetectResponse:
    try:
        from analytics.anomaly.detectors import AnomalyDetector
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Anomaly detector module unavailable: {exc}",
        )

    # ── Resolve series ───────────────────────────────────────────────────────
    if body.custom_series is not None:
        series = body.custom_series
        if len(series) < 4:
            raise HTTPException(
                status_code=422,
                detail="custom_series must have at least 4 data points.",
            )
        if body.custom_labels is not None:
            if len(body.custom_labels) != len(series):
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"custom_labels length ({len(body.custom_labels)}) "
                        f"must match custom_series length ({len(series)})."
                    ),
                )
            labels = body.custom_labels
        else:
            labels = [str(i) for i in range(len(series))]
        granularity = "custom"
    elif body.granularity == "daily":
        labels, series = _load_daily_revenue()
        granularity = "daily"
    else:
        labels, series = _load_monthly_revenue()
        granularity = "monthly"

    # ── Run detector ─────────────────────────────────────────────────────────
    try:
        detector = AnomalyDetector(threshold=body.zscore_threshold)
        result = detector.detect(series)
        trail = detector.method_trail
    except RuntimeError as exc:
        # All three methods failed — extremely unlikely but handle gracefully
        raise HTTPException(
            status_code=500,
            detail=f"All anomaly detection methods failed: {exc}",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Anomaly detection error: {exc}",
        )

    # ── Build anomaly points ─────────────────────────────────────────────────
    anomalies: List[AnomalyPoint] = []
    for i, idx in enumerate(result.anomaly_indices):
        if 0 <= idx < len(series):
            anomalies.append(
                AnomalyPoint(
                    index=idx,
                    label=labels[idx],
                    value=round(float(series[idx]), 2),
                    score=round(float(result.scores[i]), 4)
                    if i < len(result.scores)
                    else 0.0,
                )
            )

    # Sort anomalies by score descending (most anomalous first)
    anomalies.sort(key=lambda a: a.score, reverse=True)

    method_used = result.method
    chart = _anomaly_chart(
        labels=labels,
        values=[round(v, 2) for v in series],
        anomaly_indices=result.anomaly_indices,
        method=method_used,
        granularity=granularity,
    )

    # ── Append to history ────────────────────────────────────────────────────
    detection_id = len(_HISTORY) + 1
    _HISTORY.append({
        "detection_id": detection_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "granularity": granularity,
        "series_length": len(series),
        "method_used": method_used,
        "anomaly_count": len(anomalies),
        "requested_by": _user,
    })

    return DetectResponse(
        granularity=granularity,
        series_length=len(series),
        method_used=method_used,
        method_trail=trail,
        anomaly_count=len(anomalies),
        anomalies=anomalies,
        series_labels=labels,
        series_values=[round(v, 2) for v in series],
        chart=chart,
    )


@router.get(
    "/history",
    response_model=HistoryResponse,
    summary="Detection History",
    description=(
        "Return the last N anomaly detection runs (in-memory, max 50, "
        "cleared on server restart). "
        "Use limit query param to control how many entries are returned."
    ),
)
def detection_history(
    limit: int = Query(
        default=20,
        ge=1,
        le=50,
        description="Number of most-recent history entries to return.",
    ),
    _user: str = Depends(_require_auth),
) -> HistoryResponse:
    entries = list(_HISTORY)[-limit:]
    return HistoryResponse(
        total_stored=len(_HISTORY),
        entries=[HistoryEntry(**e) for e in entries],
    )


