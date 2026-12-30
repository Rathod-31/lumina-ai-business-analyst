"""
api/routes/advanced_analytics.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 4 — Advanced Analytics routes.

Endpoints:
  POST /api/analytics/causal   → Causal ATE estimation (DoWhy → regression → diff-in-means)
  POST /api/analytics/whatif   → What-If scenario simulation (pure Python)
  POST /api/analytics/explain  → Feature importance / explainability (SHAP → permutation → native)

Auth: Bearer token (Header-based, same pattern as all previous routes)
Data: Reads from sample_data/business.sqlite3 for DB-backed modes.
      All endpoints also accept fully custom input vectors.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Advanced Analytics"])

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
# Database helpers
# ─────────────────────────────────────────────────────────────────────────────
def _check_db() -> None:
    if not _DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Database not found at {_DB_PATH}",
        )


def _load_sales_features() -> tuple[List[List[float]], List[float], List[str]]:
    """
    Load (quantity, unit_price) as features and revenue as outcome from sales.
    Returns (X_rows, y, feature_names).
    Used for causal and explainability DB-backed modes.
    """
    _check_db()
    with sqlite3.connect(str(_DB_PATH)) as conn:
        rows = conn.execute(
            """
            SELECT CAST(quantity AS REAL)   AS quantity,
                   CAST(unit_price AS REAL) AS unit_price,
                   CAST(revenue AS REAL)    AS revenue
            FROM   sales
            WHERE  quantity IS NOT NULL
              AND  unit_price IS NOT NULL
              AND  revenue IS NOT NULL
            """
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="No sales data found.")
    X = [[r[0], r[1]] for r in rows]
    y = [float(r[2]) for r in rows]
    return X, y, ["quantity", "unit_price"]


def _load_revenue_drivers() -> Dict[str, float]:
    """
    Return average values of key business drivers from the sales table.
    Used as the baseline for What-If simulation in DB mode.
    """
    _check_db()
    with sqlite3.connect(str(_DB_PATH)) as conn:
        row = conn.execute(
            """
            SELECT AVG(CAST(quantity   AS REAL)) AS avg_quantity,
                   AVG(CAST(unit_price AS REAL)) AS avg_unit_price,
                   AVG(CAST(revenue    AS REAL)) AS avg_revenue,
                   COUNT(*)                      AS order_count
            FROM   sales
            """
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="No sales data found.")
    return {
        "avg_quantity":   round(float(row[0] or 0), 4),
        "avg_unit_price": round(float(row[1] or 0), 4),
        "avg_revenue":    round(float(row[2] or 0), 4),
        "order_count":    round(float(row[3] or 0), 4),
    }


def _build_treatment_from_db() -> tuple[List[int], List[float]]:
    """
    Derive a binary treatment from unit_price quartile.
    Top-50% price = treatment=1 (premium pricing), bottom-50% = treatment=0.
    Outcome = revenue.
    Used for DB-backed causal estimation.
    """
    _check_db()
    with sqlite3.connect(str(_DB_PATH)) as conn:
        rows = conn.execute(
            """
            SELECT CAST(unit_price AS REAL) AS unit_price,
                   CAST(revenue    AS REAL) AS revenue
            FROM   sales
            WHERE  unit_price IS NOT NULL
              AND  revenue IS NOT NULL
            ORDER  BY unit_price
            """
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="No sales data found.")
    prices   = [float(r[0]) for r in rows]
    revenues = [float(r[1]) for r in rows]
    median   = sorted(prices)[len(prices) // 2]
    treatment = [1 if p >= median else 0 for p in prices]
    return treatment, revenues


# ─────────────────────────────────────────────────────────────────────────────
# Lumina Chart.js builders
# ─────────────────────────────────────────────────────────────────────────────
def _waterfall_chart(
    baseline: float,
    scenario: float,
    delta: float,
    driver_changes: Dict[str, float],
    baseline_drivers: Dict[str, float],
) -> Dict[str, Any]:
    """
    Horizontal bar chart showing baseline → driver changes → scenario outcome.
    """
    labels = ["Baseline"] + list(driver_changes.keys()) + ["Scenario"]
    base_vals: List[Optional[float]] = [baseline] + [None] * len(driver_changes) + [scenario]
    delta_vals: List[Optional[float]] = [None]
    for k, new_v in driver_changes.items():
        old_v = baseline_drivers.get(k, new_v)
        # Approximate contribution: delta * (driver_change / total_driver_sum)
        delta_vals.append(round(new_v - old_v, 4))
    delta_vals.append(None)

    bar_colors = (
        ["#8AB4D6"]
        + ["#E5B15C" if (v or 0) >= 0 else "#E85A4F" for v in delta_vals[1:-1]]
        + ["#6FB8B2"]
    )

    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [
                {
                    "label": "Value",
                    "data": base_vals,
                    "backgroundColor": bar_colors,
                    "borderColor": "#0E2038",
                    "borderWidth": 1,
                    "borderRadius": 4,
                },
                {
                    "label": "Driver Change",
                    "data": delta_vals,
                    "backgroundColor": [
                        "transparent" if v is None else
                        "rgba(229,177,92,0.7)" if (v or 0) >= 0 else
                        "rgba(232,90,79,0.7)"
                        for v in delta_vals
                    ],
                    "borderColor": "#E5B15C",
                    "borderWidth": 1,
                    "borderRadius": 4,
                },
            ],
        },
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
                    "text": f"What-If Scenario — Δ {delta:+.2f} ({'+' if delta >= 0 else ''}{round(delta/baseline*100 if baseline else 0, 2)}%)",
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
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "JetBrains Mono", "size": 11},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
            },
        },
    }


def _importance_chart(
    importances: Dict[str, float],
    method: str,
) -> Dict[str, Any]:
    """
    Horizontal bar chart — feature importances sorted by absolute value.
    """
    sorted_items = sorted(importances.items(), key=lambda kv: abs(kv[1]), reverse=True)
    labels = [k for k, _ in sorted_items]
    values = [round(v, 6) for _, v in sorted_items]
    colors = ["#E85A4F" if v < 0 else "#8AB4D6" for v in values]

    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": f"Importance ({method})",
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
                    "text": f"Feature Importances [{method}]",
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
                        "text": "Importance Score",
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
                    "ticks": {
                        "color": "#5A7A9A",
                        "font": {"family": "Inter", "size": 12},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
            },
        },
    }


def _causal_chart(
    ate: float,
    method: str,
    treatment_label: str,
    outcome_label: str,
    treated_mean: Optional[float],
    control_mean: Optional[float],
) -> Dict[str, Any]:
    """
    Bar chart showing control mean, treated mean, and ATE arrow.
    """
    labels = ["Control Group", "Treated Group"]
    values = [
        round(control_mean, 2) if control_mean is not None else 0.0,
        round(treated_mean, 2) if treated_mean is not None else 0.0,
    ]
    return {
        "type": "bar",
        "data": {
            "labels": labels,
            "datasets": [{
                "label": outcome_label,
                "data": values,
                "backgroundColor": ["#8AB4D6", "#E5B15C"],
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
                    "text": (
                        f"Causal ATE: {ate:+.2f} | Treatment: {treatment_label} "
                        f"→ {outcome_label} [{method}]"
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
                        "font": {"family": "Inter", "size": 12},
                    },
                    "grid": {"color": "rgba(138,180,214,0.07)"},
                },
                "y": {
                    "title": {
                        "display": True,
                        "text": outcome_label,
                        "color": "#5A7A9A",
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
class CausalRequest(BaseModel):
    mode: Literal["db", "custom"] = Field(
        default="db",
        description=(
            "db: derive treatment/outcome from sales table "
            "(unit_price above median = treated, outcome = revenue). "
            "custom: supply treatment, outcome, covariates directly."
        ),
    )
    treatment: Optional[List[int]] = Field(
        default=None,
        description="Binary treatment vector (0/1). Required when mode=custom.",
        examples=[[0, 1, 0, 1, 1, 0]],
    )
    outcome: Optional[List[float]] = Field(
        default=None,
        description="Continuous outcome vector. Required when mode=custom.",
        examples=[[100.0, 250.0, 120.0, 300.0, 280.0, 90.0]],
    )
    covariates: Optional[List[List[float]]] = Field(
        default=None,
        description=(
            "Optional list of covariate vectors (each same length as treatment). "
            "Enables regression-adjusted estimation."
        ),
    )
    treatment_label: str = Field(
        default="Premium Pricing",
        description="Human-readable label for the treatment variable.",
    )
    outcome_label: str = Field(
        default="Revenue (USD)",
        description="Human-readable label for the outcome variable.",
    )


class WhatIfRequest(BaseModel):
    mode: Literal["db", "custom"] = Field(
        default="db",
        description=(
            "db: use average sales drivers from the database as baseline. "
            "custom: supply your own baseline_drivers."
        ),
    )
    baseline_drivers: Optional[Dict[str, float]] = Field(
        default=None,
        description=(
            "Baseline driver values. Required when mode=custom. "
            "In db mode, populated automatically from the database averages."
        ),
        examples=[{"price": 100.0, "marketing_spend": 5000.0, "headcount": 20.0}],
    )
    changes: Dict[str, float] = Field(
        description=(
            "Driver changes to apply. Keys must match keys in baseline_drivers. "
            "Values are % change when pct=true, absolute change when pct=false."
        ),
        examples=[{"avg_unit_price": 10.0, "avg_quantity": -5.0}],
    )
    pct: bool = Field(
        default=True,
        description="True = changes are % deltas. False = absolute deltas.",
    )
    weights: Optional[Dict[str, float]] = Field(
        default=None,
        description=(
            "Optional driver weights for the linear outcome model. "
            "Defaults to 1.0 per driver. "
            "Ignored when a custom model_fn is active."
        ),
    )


class ExplainRequest(BaseModel):
    mode: Literal["db", "custom"] = Field(
        default="db",
        description=(
            "db: train LinearRegression on (quantity, unit_price) → revenue "
            "from the database, then explain feature importances. "
            "custom: supply X, y, feature_names directly."
        ),
    )
    X: Optional[List[List[float]]] = Field(
        default=None,
        description="Feature matrix (list of rows). Required when mode=custom.",
        examples=[[[5, 100.0], [3, 200.0], [8, 150.0]]],
    )
    y: Optional[List[float]] = Field(
        default=None,
        description="Target vector. Required when mode=custom.",
        examples=[[500.0, 600.0, 1200.0]],
    )
    feature_names: Optional[List[str]] = Field(
        default=None,
        description="Feature names. Required when mode=custom.",
        examples=[["quantity", "unit_price"]],
    )
    top_n: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Number of top features to return.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class CausalResponse(BaseModel):
    mode: str
    method_used: str
    method_trail: List[str]
    treatment_label: str
    outcome_label: str
    ate: float = Field(description="Average Treatment Effect")
    note: str
    sample_size: int
    treated_count: int
    control_count: int
    treated_mean_outcome: Optional[float]
    control_mean_outcome: Optional[float]
    chart: Dict[str, Any]


class WhatIfResponse(BaseModel):
    mode: str
    pct_mode: bool
    baseline: float
    scenario: float
    delta: float
    pct_change: float
    baseline_drivers: Dict[str, float]
    scenario_drivers: Dict[str, float]
    changes_applied: Dict[str, float]
    chart: Dict[str, Any]


class FeatureImportance(BaseModel):
    feature: str
    importance: float
    rank: int


class ExplainResponse(BaseModel):
    mode: str
    method_used: str
    method_trail: List[str]
    feature_names: List[str]
    top_n: int
    importances: List[FeatureImportance]
    chart: Dict[str, Any]


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/causal",
    response_model=CausalResponse,
    summary="Causal ATE Estimation",
    description=(
        "Estimate the Average Treatment Effect (ATE) of a binary treatment on "
        "a continuous outcome.\n\n"
        "**Fallback order:** DoWhy → regression-adjusted → diff-in-means.\n\n"
        "**DB mode:** treatment = unit_price above median (premium pricing), "
        "outcome = revenue.\n\n"
        "**Custom mode:** supply treatment (0/1 list), outcome (float list), "
        "and optional covariates."
    ),
)
def causal_estimation(
    body: CausalRequest,
    _user: str = Depends(_require_auth),
) -> CausalResponse:
    try:
        from analytics.causal.causal import CausalEstimator
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Causal module unavailable: {exc}",
        )

    # ── Resolve treatment + outcome vectors ──────────────────────────────────
    if body.mode == "db":
        treatment, outcome = _build_treatment_from_db()
        covariates = None
    else:
        if body.treatment is None or body.outcome is None:
            raise HTTPException(
                status_code=422,
                detail="mode=custom requires both 'treatment' and 'outcome' fields.",
            )
        if len(body.treatment) != len(body.outcome):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"treatment length ({len(body.treatment)}) must equal "
                    f"outcome length ({len(body.outcome)})."
                ),
            )
        treatment = body.treatment
        outcome   = body.outcome
        covariates = body.covariates

    # ── Run estimator ────────────────────────────────────────────────────────
    try:
        estimator = CausalEstimator()
        result = estimator.estimate(
            treatment=treatment,
            outcome=outcome,
            covariates=covariates,
        )
        trail = estimator.trail
    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"All causal estimation methods failed: {exc}",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Causal estimation error: {exc}",
        )

    # ── Compute group means for chart ────────────────────────────────────────
    treated_outcomes = [outcome[i] for i, t in enumerate(treatment) if t == 1]
    control_outcomes = [outcome[i] for i, t in enumerate(treatment) if t == 0]
    treated_mean = sum(treated_outcomes) / len(treated_outcomes) if treated_outcomes else None
    control_mean = sum(control_outcomes) / len(control_outcomes) if control_outcomes else None

    chart = _causal_chart(
        ate=result.ate,
        method=result.method,
        treatment_label=body.treatment_label,
        outcome_label=body.outcome_label,
        treated_mean=treated_mean,
        control_mean=control_mean,
    )

    return CausalResponse(
        mode=body.mode,
        method_used=result.method,
        method_trail=trail,
        treatment_label=body.treatment_label,
        outcome_label=body.outcome_label,
        ate=round(result.ate, 4),
        note=result.note,
        sample_size=len(treatment),
        treated_count=len(treated_outcomes),
        control_count=len(control_outcomes),
        treated_mean_outcome=round(treated_mean, 2) if treated_mean is not None else None,
        control_mean_outcome=round(control_mean, 2) if control_mean is not None else None,
        chart=chart,
    )


@router.post(
    "/whatif",
    response_model=WhatIfResponse,
    summary="What-If Scenario Simulation",
    description=(
        "Apply percentage or absolute changes to business driver inputs and "
        "compute the resulting outcome shift.\n\n"
        "**DB mode:** baseline drivers are automatically pulled from the "
        "database (avg quantity, avg unit_price, avg revenue, order_count). "
        "Apply changes to any of these keys.\n\n"
        "**Custom mode:** supply your own baseline_drivers dict.\n\n"
        "Uses a weighted linear outcome model (weights default to 1.0 per driver)."
    ),
)
def whatif_simulation(
    body: WhatIfRequest,
    _user: str = Depends(_require_auth),
) -> WhatIfResponse:
    try:
        from analytics.scenarios.whatif import WhatIfSimulator
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"WhatIf module unavailable: {exc}",
        )

    # ── Resolve baseline ─────────────────────────────────────────────────────
    if body.mode == "db":
        baseline_drivers = _load_revenue_drivers()
    else:
        if body.baseline_drivers is None:
            raise HTTPException(
                status_code=422,
                detail="mode=custom requires 'baseline_drivers' field.",
            )
        baseline_drivers = body.baseline_drivers

    # ── Validate changes keys exist in baseline ──────────────────────────────
    unknown_keys = [k for k in body.changes if k not in baseline_drivers]
    if unknown_keys:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Change keys not found in baseline_drivers: {unknown_keys}. "
                f"Available keys: {list(baseline_drivers.keys())}"
            ),
        )

    # ── Run simulation ───────────────────────────────────────────────────────
    try:
        simulator = WhatIfSimulator(weights=body.weights)
        result = simulator.simulate(
            baseline_drivers=baseline_drivers,
            changes=body.changes,
            pct=body.pct,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"What-If simulation failed: {exc}",
        )

    chart = _waterfall_chart(
        baseline=result.baseline,
        scenario=result.scenario,
        delta=result.delta,
        driver_changes=result.drivers,
        baseline_drivers=baseline_drivers,
    )

    return WhatIfResponse(
        mode=body.mode,
        pct_mode=body.pct,
        baseline=result.baseline,
        scenario=result.scenario,
        delta=result.delta,
        pct_change=result.pct_change,
        baseline_drivers=baseline_drivers,
        scenario_drivers=result.drivers,
        changes_applied=body.changes,
        chart=chart,
    )


@router.post(
    "/explain",
    response_model=ExplainResponse,
    summary="Feature Importance / Explainability",
    description=(
        "Explain feature importances for a fitted model.\n\n"
        "**Fallback order:** SHAP → permutation importance → native "
        "(feature_importances_ / coef_).\n\n"
        "**DB mode:** trains a LinearRegression on (quantity, unit_price) → revenue "
        "from the database, then explains using native coef_ "
        "(regression coef_ is always available as final fallback).\n\n"
        "**Custom mode:** supply X (feature matrix), y (targets), "
        "feature_names. A LinearRegression is trained on your data."
    ),
)
def explain_features(
    body: ExplainRequest,
    _user: str = Depends(_require_auth),
) -> ExplainResponse:
    try:
        from analytics.explainability.explainer import ModelExplainer
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Explainer module unavailable: {exc}",
        )

    try:
        from sklearn.linear_model import LinearRegression
        import numpy as np
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"scikit-learn is required: {exc}",
        )

    # ── Resolve X, y, feature_names ─────────────────────────────────────────
    if body.mode == "db":
        X_raw, y_raw, feature_names = _load_sales_features()
    else:
        if body.X is None or body.y is None or body.feature_names is None:
            raise HTTPException(
                status_code=422,
                detail="mode=custom requires 'X', 'y', and 'feature_names' fields.",
            )
        if len(body.X) != len(body.y):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"X rows ({len(body.X)}) must equal y length ({len(body.y)})."
                ),
            )
        if body.X and len(body.X[0]) != len(body.feature_names):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"feature_names length ({len(body.feature_names)}) must match "
                    f"X column count ({len(body.X[0])})."
                ),
            )
        X_raw        = body.X
        y_raw        = body.y
        feature_names = body.feature_names

    # ── Train a model to explain ─────────────────────────────────────────────
    try:
        X_arr = np.array(X_raw, dtype=float)
        y_arr = np.array(y_raw, dtype=float)
        model = LinearRegression()
        model.fit(X_arr, y_arr)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Model training failed: {exc}",
        )

    # ── Run explainer ────────────────────────────────────────────────────────
    try:
        explainer = ModelExplainer(model=model, feature_names=feature_names)
        explanation = explainer.explain(X_arr, y_arr)
        trail = explainer.trail
    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"All explanation methods failed: {exc}",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Explanation error: {exc}",
        )

    # ── Build ranked importance list ─────────────────────────────────────────
    top_items = explanation.top(n=body.top_n)
    importances = [
        FeatureImportance(
            feature=feat,
            importance=round(float(imp), 6),
            rank=rank + 1,
        )
        for rank, (feat, imp) in enumerate(top_items)
    ]

    chart = _importance_chart(
        importances=explanation.importances,
        method=explanation.method,
    )

    return ExplainResponse(
        mode=body.mode,
        method_used=explanation.method,
        method_trail=trail,
        feature_names=feature_names,
        top_n=body.top_n,
        importances=importances,
        chart=chart,
    )


