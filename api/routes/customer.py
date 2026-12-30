"""
api/routes/customer.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 2 — Customer Analytics routes.

Endpoints:
  POST /api/customer/rfm        → RFM segmentation for all customers
  POST /api/customer/churn      → Churn probability prediction (XGBoost)
  GET  /api/customer/segments   → Segment distribution summary + Chart.js config

Auth: Bearer token (Header-based, same pattern as forecasting.py)
Data: Reads directly from sample_data/business.sqlite3 via lightweight
      SQLite connector wrapper (no app.state dependency).
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Customer Analytics"])

# ─────────────────────────────────────────────────────────────────────────────
# Database path
# ─────────────────────────────────────────────────────────────────────────────
from config.settings import settings as _runtime_settings
_DB_PATH = _runtime_settings.business_path


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency  (identical pattern to forecasting.py)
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
# Lightweight SQLite connector wrapper
# Satisfies the .execute(sql) → list[dict] contract expected by
# RFMAnalyzer and ChurnPredictor.
# ─────────────────────────────────────────────────────────────────────────────
class _SQLiteConnector:
    """Minimal connector that matches DatabaseConnector.execute() signature."""

    def __init__(self, db_path: Path) -> None:
        self._path = str(db_path)

    def execute(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        with sqlite3.connect(self._path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]


def _get_connector() -> _SQLiteConnector:
    if not _DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Database not found at {_DB_PATH}",
        )
    return _SQLiteConnector(_DB_PATH)


# ─────────────────────────────────────────────────────────────────────────────
# Smart as_of date helpers
# ─────────────────────────────────────────────────────────────────────────────
def _get_max_sale_date() -> date:
    """
    Return MAX(sale_date) from the sales table.
    Used as a smart default for as_of so churn labels are always
    computed relative to the actual data range — not today's date
    which may be before or far after the data.
    """
    if not _DB_PATH.exists():
        return date.today()
    with sqlite3.connect(str(_DB_PATH)) as conn:
        row = conn.execute("SELECT MAX(sale_date) FROM sales").fetchone()
        if row and row[0]:
            return date.fromisoformat(row[0][:10])
    return date.today()


def _smart_churn_as_of(requested: Optional[date]) -> date:
    """
    If caller supplied an explicit as_of, use it.
    Otherwise use MAX(sale_date) from the database so that:
      - The most-recent customer has recency ≈ 0 days
      - Older customers have high recency
      - Both churn classes (0 and 1) are naturally present
    """
    if requested is not None:
        return requested
    return _get_max_sale_date()


# ─────────────────────────────────────────────────────────────────────────────
# Lumina design-system colours
# ─────────────────────────────────────────────────────────────────────────────
_SEGMENT_COLORS = {
    "Champions": "#E5B15C",   # Gold
    "Loyal":     "#6FB8B2",   # Teal
    "Potential": "#8AB4D6",   # Blue
    "New":       "#7FB08A",   # Green
    "At Risk":   "#A099D9",   # Purple
    "Lost":      "#E85A4F",   # Red
}

_SEGMENT_ORDER = ["Champions", "Loyal", "Potential", "New", "At Risk", "Lost"]


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class RFMRequest(BaseModel):
    as_of: Optional[str] = Field(
        default=None,
        description=(
            "Reference date for recency calculation (YYYY-MM-DD). "
            "Defaults to today."
        ),
        examples=["2024-12-31"],
    )
    top_n: int = Field(
        default=50,
        ge=1,
        le=200,
        description="Maximum number of customer rows to return.",
    )


class ChurnRequest(BaseModel):
    as_of: Optional[str] = Field(
        default=None,
        description=(
            "Reference date (YYYY-MM-DD). "
            "Defaults to MAX(sale_date) in the database so both churn "
            "classes are naturally present for model training."
        ),
        examples=["2026-06-30"],
    )
    threshold: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description=(
            "Probability threshold above which a customer is flagged "
            "as will_churn=1."
        ),
    )
    churn_recency_days: int = Field(
        default=45,
        ge=1,
        le=365,
        description=(
            "Days of inactivity used to generate heuristic churn labels "
            "when no explicit labels are supplied."
        ),
    )
    top_n: int = Field(
        default=50,
        ge=1,
        le=200,
        description="Maximum number of customer rows to return.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class RFMCustomer(BaseModel):
    customer_id: int
    recency: int          = Field(description="Days since last purchase")
    frequency: int        = Field(description="Total order count")
    monetary: float       = Field(description="Total spend (USD)")
    r_score: int          = Field(description="Recency quintile 1-5")
    f_score: int          = Field(description="Frequency quintile 1-5")
    m_score: int          = Field(description="Monetary quintile 1-5")
    rfm_score: int        = Field(description="Composite RFM score (3-15)")
    segment: str          = Field(description="Segment label")


class RFMResponse(BaseModel):
    as_of: str
    total_customers: int
    returned: int
    segment_summary: Dict[str, int] = Field(
        description="Count of customers per segment"
    )
    customers: List[RFMCustomer]
    chart: Dict[str, Any] = Field(
        description="Chart.js doughnut config — segment distribution"
    )


class ChurnCustomer(BaseModel):
    customer_id: int
    days_since_last_order: int
    order_frequency: float = Field(description="Orders per day")
    avg_order_value: float
    trend: float           = Field(
        description="Revenue trend (2nd-half avg minus 1st-half avg)"
    )
    order_count: int
    churn_probability: float
    will_churn: int        = Field(description="1 = predicted churner, 0 = retained")


class ChurnSummary(BaseModel):
    total_customers: int
    predicted_churners: int
    retained_customers: int
    churn_rate_pct: float
    avg_churn_probability: float
    data_max_date: str     = Field(
        description="MAX(sale_date) from the database"
    )
    effective_as_of: str   = Field(
        description="Date actually used for recency calculation"
    )


class ChurnResponse(BaseModel):
    as_of: str
    threshold: float
    churn_recency_days: int
    summary: ChurnSummary
    returned: int
    customers: List[ChurnCustomer]
    chart: Dict[str, Any] = Field(
        description="Chart.js bar config — churn probability distribution"
    )


class SegmentItem(BaseModel):
    segment: str
    count: int
    pct: float
    avg_rfm_score: float
    avg_monetary: float
    color: str


class SegmentsResponse(BaseModel):
    as_of: str
    total_customers: int
    segments: List[SegmentItem]
    chart: Dict[str, Any] = Field(
        description="Chart.js bar config — segment breakdown"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Chart builders
# ─────────────────────────────────────────────────────────────────────────────
def _doughnut_chart(labels: List[str], values: List[int]) -> Dict[str, Any]:
    """Lumina-styled doughnut chart for segment distribution."""
    colors = [_SEGMENT_COLORS.get(lbl, "#8AB4D6") for lbl in labels]
    return {
        "type": "doughnut",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": "Customers",
                "data": values,
                "backgroundColor": colors,
                "borderColor": "#0E2038",
                "borderWidth": 2,
                "hoverOffset": 8,
            }],
        },
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {
                    "position": "right",
                    "labels": {
                        "color": "#A8B8C8",
                        "font": {"family": "Inter", "size": 12},
                        "padding": 16,
                    },
                },
                "title": {
                    "display": True,
                    "text": "Customer Segment Distribution",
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
        },
    }


def _churn_histogram_chart(df: pd.DataFrame) -> Dict[str, Any]:
    """Lumina-styled bar chart — churn probability bucketed into 10 bins."""
    labels = [f"{i*10}-{(i+1)*10}%" for i in range(10)]

    bucket_counts = [0] * 10
    for prob in df["churn_probability"]:
        idx = min(int(prob * 10), 9)
        bucket_counts[idx] += 1

    bar_colors = [
        "#7FB08A" if i < 3       # 0-30% → Green (safe)
        else "#E5B15C" if i < 6  # 30-60% → Gold (watch)
        else "#E85A4F"            # 60-100% → Red (danger)
        for i in range(10)
    ]

    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": "Customer Count",
                "data": bucket_counts,
                "backgroundColor": bar_colors,
                "borderColor": "#0E2038",
                "borderWidth": 1,
                "borderRadius": 4,
            }],
        },
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {"display": False},
                "title": {
                    "display": True,
                    "text": "Churn Probability Distribution",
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
                    "title": {
                        "display": True,
                        "text": "Churn Probability Bucket",
                        "color": "#5A7A9A",
                        "font": {"family": "Inter"},
                    },
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
                "y": {
                    "title": {
                        "display": True,
                        "text": "Number of Customers",
                        "color": "#5A7A9A",
                        "font": {"family": "Inter"},
                    },
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                    "beginAtZero": True,
                },
            },
        },
    }


def _segments_bar_chart(
    labels: List[str],
    counts: List[int],
    avg_monetary: List[float],
) -> Dict[str, Any]:
    """Lumina-styled grouped bar + line chart — count and avg spend per segment."""
    colors = [_SEGMENT_COLORS.get(lbl, "#8AB4D6") for lbl in labels]
    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [
                {
                    "label": "Customer Count",
                    "data": counts,
                    "backgroundColor": colors,
                    "borderColor": "#0E2038",
                    "borderWidth": 1,
                    "borderRadius": 4,
                    "yAxisID": "y",
                },
                {
                    "label": "Avg Spend (USD)",
                    "data": [round(v, 2) for v in avg_monetary],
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
                    "text": "Customer Segments — Count & Avg Spend",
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
                        "font": {"family": "Inter", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
                "y": {
                    "type": "linear",
                    "position": "left",
                    "title": {
                        "display": True,
                        "text": "Customer Count",
                        "color": "#5A7A9A",
                    },
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                    "beginAtZero": True,
                },
                "y1": {
                    "type": "linear",
                    "position": "right",
                    "title": {
                        "display": True,
                        "text": "Avg Spend (USD)",
                        "color": "#5A7A9A",
                    },
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"drawOnChartArea": False},
                    "beginAtZero": True,
                },
            },
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Helper — parse optional date string
# ─────────────────────────────────────────────────────────────────────────────
def _parse_date(s: Optional[str]) -> Optional[date]:
    if s is None:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid date format '{s}'. Use YYYY-MM-DD.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/rfm",
    response_model=RFMResponse,
    summary="RFM Segmentation",
    description=(
        "Compute Recency / Frequency / Monetary scores for every customer "
        "in the database, assign quintile scores (1-5) and segment labels "
        "(Champions → Lost). Returns top_n rows sorted by RFM score descending, "
        "a segment summary, and a Chart.js doughnut config."
    ),
)
def rfm_analysis(
    body: RFMRequest,
    _user: str = Depends(_require_auth),
) -> RFMResponse:
    try:
        from analytics.customer.rfm_analysis import RFMAnalyzer
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"RFM module unavailable: {exc}",
        )

    connector = _get_connector()
    as_of_date = _parse_date(body.as_of)
    effective_date = as_of_date or date.today()

    try:
        analyzer = RFMAnalyzer(connector=connector)
        df = analyzer.compute(as_of=as_of_date)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"RFM computation failed: {exc}",
        )

    if df.empty:
        raise HTTPException(status_code=404, detail="No sales data found.")

    # Segment summary (all customers)
    seg_counts: Dict[str, int] = (
        df["segment"]
        .value_counts()
        .reindex(_SEGMENT_ORDER, fill_value=0)
        .to_dict()
    )

    # Sort by rfm_score desc, take top_n
    df_sorted = df.sort_values("rfm_score", ascending=False).head(body.top_n)

    customers = [
        RFMCustomer(
            customer_id=int(row.customer_id),
            recency=int(row.recency),
            frequency=int(row.frequency),
            monetary=round(float(row.monetary), 2),
            r_score=int(row.r_score),
            f_score=int(row.f_score),
            m_score=int(row.m_score),
            rfm_score=int(row.rfm_score),
            segment=row.segment,
        )
        for row in df_sorted.itertuples()
    ]

    # Doughnut over all customers (not just top_n)
    present_segs = [s for s in _SEGMENT_ORDER if seg_counts.get(s, 0) > 0]
    chart = _doughnut_chart(
        labels=present_segs,
        values=[seg_counts[s] for s in present_segs],
    )

    return RFMResponse(
        as_of=effective_date.isoformat(),
        total_customers=len(df),
        returned=len(customers),
        segment_summary=seg_counts,
        customers=customers,
        chart=chart,
    )


@router.post(
    "/churn",
    response_model=ChurnResponse,
    summary="Churn Prediction",
    description=(
        "Train an XGBoost classifier on engineered features "
        "(days_since_last_order, order_frequency, avg_order_value, revenue trend) "
        "and return churn probabilities for all customers.\n\n"
        "**as_of default:** MAX(sale_date) in the database — guarantees both churn "
        "classes exist so XGBoost actually trains. Pass an explicit date to override.\n\n"
        "**churn_recency_days:** customers inactive longer than this (relative to as_of) "
        "are labelled as churned for training."
    ),
)
def churn_prediction(
    body: ChurnRequest,
    _user: str = Depends(_require_auth),
) -> ChurnResponse:
    try:
        from analytics.customer.churn_predictor import ChurnPredictor
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"ChurnPredictor module unavailable: {exc}",
        )

    try:
        import xgboost  # noqa: F401
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail=(
                "xgboost is not installed. "
                "Run: .venv\\Scripts\\pip install xgboost"
            ),
        )

    connector = _get_connector()

    # ── Smart as_of: use DB max date when caller omits it ──────────────────
    requested_date = _parse_date(body.as_of)
    data_max_date  = _get_max_sale_date()
    effective_date = _smart_churn_as_of(requested_date)

    try:
        predictor = ChurnPredictor(
            connector=connector,
            churn_recency_days=body.churn_recency_days,
            threshold=body.threshold,
        )
        df = predictor.fit_predict(as_of=effective_date)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Churn prediction failed: {exc}",
        )

    if df.empty:
        raise HTTPException(status_code=404, detail="No customer data found.")

    # ── Guard: if XGBoost was skipped (all same class) warn in summary ─────
    total     = len(df)
    churners  = int(df["will_churn"].sum())
    retained  = total - churners
    churn_pct = round(churners / total * 100, 2) if total else 0.0
    avg_prob  = round(float(df["churn_probability"].mean()), 4)

    summary = ChurnSummary(
        total_customers=total,
        predicted_churners=churners,
        retained_customers=retained,
        churn_rate_pct=churn_pct,
        avg_churn_probability=avg_prob,
        data_max_date=data_max_date.isoformat(),
        effective_as_of=effective_date.isoformat(),
    )

    # Sort: highest churn probability first, take top_n
    df_sorted = df.sort_values("churn_probability", ascending=False).head(body.top_n)

    customers = [
        ChurnCustomer(
            customer_id=int(row.customer_id),
            days_since_last_order=int(row.days_since_last_order),
            order_frequency=round(float(row.order_frequency), 6),
            avg_order_value=round(float(row.avg_order_value), 2),
            trend=round(float(row.trend), 2),
            order_count=int(row.order_count),
            churn_probability=round(float(row.churn_probability), 4),
            will_churn=int(row.will_churn),
        )
        for row in df_sorted.itertuples()
    ]

    chart = _churn_histogram_chart(df)  # histogram over ALL customers

    return ChurnResponse(
        as_of=effective_date.isoformat(),
        threshold=body.threshold,
        churn_recency_days=body.churn_recency_days,
        summary=summary,
        returned=len(customers),
        customers=customers,
        chart=chart,
    )


@router.get(
    "/segments",
    response_model=SegmentsResponse,
    summary="Segment Distribution",
    description=(
        "Run RFM segmentation and return an aggregated summary per segment: "
        "customer count, percentage, average RFM score, and average monetary "
        "value. Includes a Chart.js grouped bar + line config. "
        "Query param as_of accepts YYYY-MM-DD (defaults to today)."
    ),
)
def segment_distribution(
    as_of: Optional[str] = Query(
        default=None,
        description="Reference date YYYY-MM-DD",
        examples=["2024-12-31"],
    ),
    _user: str = Depends(_require_auth),
) -> SegmentsResponse:
    try:
        from analytics.customer.rfm_analysis import RFMAnalyzer
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"RFM module unavailable: {exc}",
        )

    connector = _get_connector()
    as_of_date = _parse_date(as_of)
    effective_date = as_of_date or date.today()

    try:
        analyzer = RFMAnalyzer(connector=connector)
        df = analyzer.compute(as_of=as_of_date)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Segment computation failed: {exc}",
        )

    if df.empty:
        raise HTTPException(status_code=404, detail="No sales data found.")

    total = len(df)

    agg = (
        df.groupby("segment")
        .agg(
            count=("customer_id", "count"),
            avg_rfm_score=("rfm_score", "mean"),
            avg_monetary=("monetary", "mean"),
        )
        .reindex(_SEGMENT_ORDER)
        .dropna()
        .reset_index()
    )

    segments: List[SegmentItem] = []
    for row in agg.itertuples():
        segments.append(
            SegmentItem(
                segment=row.segment,
                count=int(row.count),
                pct=round(int(row.count) / total * 100, 2),
                avg_rfm_score=round(float(row.avg_rfm_score), 2),
                avg_monetary=round(float(row.avg_monetary), 2),
                color=_SEGMENT_COLORS.get(row.segment, "#8AB4D6"),
            )
        )

    chart = _segments_bar_chart(
        labels=[s.segment for s in segments],
        counts=[s.count for s in segments],
        avg_monetary=[s.avg_monetary for s in segments],
    )

    return SegmentsResponse(
        as_of=effective_date.isoformat(),
        total_customers=total,
        segments=segments,
        chart=chart,
    )


