"""
api/routes/forecasting.py
─────────────────────────────────────────────────────────────────────────────
Lumina AI — Forecasting API Routes (Phase 1, Step 1)

Exposes Prophet / ARIMA / XGBoost / LSTM / Ensemble forecasters as REST
endpoints.  Each endpoint:
  1. Loads time-series data from the SQLite database (aggregated by date).
  2. Runs the requested forecaster.
  3. Returns a uniform JSON payload the frontend can render as a chart.

All endpoints require a valid JWT Bearer token.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

# ── Auth (re-use the existing security module) ────────────────────────────
from api.security import decode_token

# ── Forecasters ───────────────────────────────────────────────────────────
from analytics.forecasting.arima_forecaster import ARIMAForecaster
from analytics.forecasting.prophet_forecaster import ProphetForecaster
from analytics.forecasting.xgboost_forecaster import XGBoostForecaster
from analytics.forecasting.lstm_forecaster import LSTMForecaster
from analytics.forecasting.ensemble_forecaster import EnsembleForecaster
from analytics.forecasting.base import ForecastResult

logger = logging.getLogger("lumina.forecasting")

# ── Router ────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Forecasting"])


# ── Auth dependency (matches api/main.py's pattern) ──────────────────────
def _require_auth(authorization: Optional[str] = Header(default=None)) -> str:
    """Validate JWT Bearer token and return username. Raises 401 on failure."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1]
    username = decode_token(token)  # returns str (username) or None
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return username


# ══════════════════════════════════════════════════════════════════════════
# REQUEST / RESPONSE SCHEMAS
# ══════════════════════════════════════════════════════════════════════════

class ForecastRequest(BaseModel):
    metric: str = Field(default="revenue", description="Metric: 'revenue' | 'quantity' | 'order_count'")
    periods: int = Field(default=30, ge=1, le=365)
    granularity: str = Field(default="daily", description="'daily' | 'weekly' | 'monthly'")


class ProphetRequest(ForecastRequest):
    country_holidays: str = Field(default="IN")


class ARIMARequest(ForecastRequest):
    seasonal: bool = Field(default=False)
    max_p: int = Field(default=2, ge=0, le=5)
    max_d: int = Field(default=2, ge=0, le=2)
    max_q: int = Field(default=2, ge=0, le=5)


class XGBoostRequest(ForecastRequest):
    n_lags: int = Field(default=7, ge=1, le=60)


class LSTMRequest(ForecastRequest):
    seq_len: int = Field(default=30, ge=5, le=120)
    epochs: int = Field(default=50, ge=5, le=500)
    hidden_size: int = Field(default=64, ge=16, le=256)


class EnsembleRequest(ForecastRequest):
    models: List[str] = Field(default=["arima", "xgboost"])


class ForecastPoint(BaseModel):
    ds: str
    yhat: float
    yhat_lower: float
    yhat_upper: float


class ForecastResponse(BaseModel):
    model: str
    metric: str
    granularity: str
    periods: int
    forecast: List[ForecastPoint]
    rmse: Optional[float]
    meta: Dict[str, Any]
    historical_dates: List[str]
    historical_values: List[float]
    chart: Dict[str, Any]
    generated_at: str


class ModelInfo(BaseModel):
    name: str
    description: str
    available: bool
    requires: List[str]


class ModelsResponse(BaseModel):
    models: List[ModelInfo]
    total: int


# ══════════════════════════════════════════════════════════════════════════
# DATABASE HELPER
# ══════════════════════════════════════════════════════════════════════════

from config.settings import settings as _runtime_settings
_DB_PATH = _runtime_settings.business_path

_SQL_TEMPLATES: Dict[str, Dict[str, str]] = {
    "revenue": {
        "daily":   "SELECT DATE(sale_date) AS period, SUM(revenue) AS value FROM sales GROUP BY DATE(sale_date) ORDER BY period",
        "weekly":  "SELECT STRFTIME('%Y-W%W', sale_date) AS period, SUM(revenue) AS value FROM sales GROUP BY STRFTIME('%Y-W%W', sale_date) ORDER BY period",
        "monthly": "SELECT STRFTIME('%Y-%m', sale_date) AS period, SUM(revenue) AS value FROM sales GROUP BY STRFTIME('%Y-%m', sale_date) ORDER BY period",
    },
    "quantity": {
        "daily":   "SELECT DATE(sale_date) AS period, SUM(quantity) AS value FROM sales GROUP BY DATE(sale_date) ORDER BY period",
        "weekly":  "SELECT STRFTIME('%Y-W%W', sale_date) AS period, SUM(quantity) AS value FROM sales GROUP BY STRFTIME('%Y-W%W', sale_date) ORDER BY period",
        "monthly": "SELECT STRFTIME('%Y-%m', sale_date) AS period, SUM(quantity) AS value FROM sales GROUP BY STRFTIME('%Y-%m', sale_date) ORDER BY period",
    },
    "order_count": {
        "daily":   "SELECT DATE(sale_date) AS period, COUNT(*) AS value FROM sales GROUP BY DATE(sale_date) ORDER BY period",
        "weekly":  "SELECT STRFTIME('%Y-W%W', sale_date) AS period, COUNT(*) AS value FROM sales GROUP BY STRFTIME('%Y-W%W', sale_date) ORDER BY period",
        "monthly": "SELECT STRFTIME('%Y-%m', sale_date) AS period, COUNT(*) AS value FROM sales GROUP BY STRFTIME('%Y-%m', sale_date) ORDER BY period",
    },
}

_SUPPORTED_METRICS = list(_SQL_TEMPLATES.keys())
_SUPPORTED_GRANULARITIES = ["daily", "weekly", "monthly"]


def _load_series(metric: str, granularity: str) -> tuple[List[str], List[float]]:
    metric = metric.lower()
    granularity = granularity.lower()

    if metric not in _SUPPORTED_METRICS:
        raise HTTPException(status_code=422, detail=f"Unsupported metric '{metric}'. Choose from: {_SUPPORTED_METRICS}")
    if granularity not in _SUPPORTED_GRANULARITIES:
        raise HTTPException(status_code=422, detail=f"Unsupported granularity '{granularity}'. Choose from: {_SUPPORTED_GRANULARITIES}")
    if not _DB_PATH.exists():
        raise HTTPException(status_code=503, detail=f"Database not found at {_DB_PATH}")

    sql = _SQL_TEMPLATES[metric][granularity]
    try:
        conn = sqlite3.connect(str(_DB_PATH))
        rows = conn.execute(sql).fetchall()
        conn.close()
    except Exception as exc:
        logger.error("DB error loading series: %s", exc)
        raise HTTPException(status_code=500, detail=f"Database error: {exc}")

    if not rows:
        raise HTTPException(status_code=404, detail=f"No data for metric='{metric}', granularity='{granularity}'.")

    dates = [str(r[0]) for r in rows]
    values = [float(r[1]) for r in rows]
    logger.info("Loaded %d %s points for metric='%s'", len(dates), granularity, metric)
    return dates, values


# ══════════════════════════════════════════════════════════════════════════
# RESPONSE BUILDER
# ══════════════════════════════════════════════════════════════════════════

def _build_response(result: ForecastResult, metric: str, granularity: str, periods: int,
                    hist_dates: List[str], hist_values: List[float]) -> ForecastResponse:
    forecast_points = [
        ForecastPoint(ds=p.ds, yhat=round(p.yhat, 4),
                      yhat_lower=round(p.yhat_lower, 4), yhat_upper=round(p.yhat_upper, 4))
        for p in result.points
    ]

    hist_window = 60
    display_hist_dates = hist_dates[-hist_window:]
    display_hist_values = hist_values[-hist_window:]
    forecast_labels = [p.ds for p in forecast_points]
    forecast_yhat = [p.yhat for p in forecast_points]
    forecast_lower = [p.yhat_lower for p in forecast_points]
    forecast_upper = [p.yhat_upper for p in forecast_points]
    none_pad_hist = [None] * len(forecast_labels)
    none_pad_fc = [None] * len(display_hist_dates)
    all_labels = display_hist_dates + forecast_labels

    chart = {
        "type": "line",
        "data": {
            "labels": all_labels,
            "datasets": [
                {"label": f"Historical {metric}", "data": display_hist_values + none_pad_hist,
                 "borderColor": "#8AB4D6", "backgroundColor": "rgba(138,180,214,0.08)",
                 "borderWidth": 2, "pointRadius": 0, "tension": 0.3, "fill": False},
                {"label": f"Forecast ({result.model.upper()})", "data": none_pad_fc + forecast_yhat,
                 "borderColor": "#E5B15C", "backgroundColor": "rgba(229,177,92,0.12)",
                 "borderWidth": 2.5, "borderDash": [6, 3], "pointRadius": 3,
                 "pointBackgroundColor": "#E5B15C", "tension": 0.3, "fill": False},
                {"label": "Upper Bound", "data": none_pad_fc + forecast_upper,
                 "borderColor": "rgba(229,177,92,0.3)", "backgroundColor": "rgba(229,177,92,0.08)",
                 "borderWidth": 1, "borderDash": [3, 3], "pointRadius": 0, "tension": 0.3, "fill": "+1"},
                {"label": "Lower Bound", "data": none_pad_fc + forecast_lower,
                 "borderColor": "rgba(229,177,92,0.3)", "backgroundColor": "rgba(229,177,92,0.08)",
                 "borderWidth": 1, "borderDash": [3, 3], "pointRadius": 0, "tension": 0.3, "fill": False},
            ],
        },
        "options": {
            "responsive": True,
            "interaction": {"mode": "index", "intersect": False},
            "plugins": {
                "legend": {"labels": {"color": "#A8B8C8", "font": {"family": "Inter", "size": 12}}},
                "tooltip": {"backgroundColor": "#162C4A", "borderColor": "rgba(138,180,214,0.25)",
                            "borderWidth": 1, "titleColor": "#F0F2E9", "bodyColor": "#A8B8C8"},
            },
            "scales": {
                "x": {"ticks": {"color": "#5A7A9A", "font": {"family": "JetBrains Mono", "size": 10}, "maxTicksLimit": 12},
                      "grid": {"color": "rgba(138,180,214,0.05)"}},
                "y": {"ticks": {"color": "#5A7A9A", "font": {"family": "JetBrains Mono", "size": 10}},
                      "grid": {"color": "rgba(138,180,214,0.08)"}},
            },
        },
    }

    return ForecastResponse(
        model=result.model, metric=metric, granularity=granularity, periods=periods,
        forecast=forecast_points, rmse=result.rmse, meta=result.meta,
        historical_dates=hist_dates, historical_values=hist_values, chart=chart,
        generated_at=datetime.utcnow().isoformat() + "Z",
    )


# ══════════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ══════════════════════════════════════════════════════════════════════════

@router.get("/models", response_model=ModelsResponse, summary="List Available Forecast Models")
def list_forecast_models(_user: str = Depends(_require_auth)) -> ModelsResponse:
    """List all forecasting models with availability status."""
    import importlib
    def _check(mod: str) -> bool:
        try:
            importlib.import_module(mod)
            return True
        except ImportError:
            return False

    models = [
        ModelInfo(name="arima",
                  description="ARIMA/SARIMA: Classical model with AIC-based order selection.",
                  available=_check("statsmodels"), requires=["statsmodels"]),
        ModelInfo(name="prophet",
                  description="Facebook Prophet with Indian holiday effects.",
                  available=_check("prophet"), requires=["prophet"]),
        ModelInfo(name="xgboost",
                  description="XGBoost gradient-boosted trees with lag features and calendar encodings.",
                  available=_check("xgboost"), requires=["xgboost", "scikit-learn"]),
        ModelInfo(name="lstm",
                  description="PyTorch LSTM neural network with MinMax scaling and early stopping.",
                  available=_check("torch"), requires=["torch", "scikit-learn"]),
        ModelInfo(name="ensemble",
                  description="Ensemble of multiple models with inverse-RMSE weighting.",
                  available=True, requires=["At least one of: arima, prophet, xgboost, lstm"]),
    ]
    return ModelsResponse(models=models, total=len(models))


@router.post("/arima", response_model=ForecastResponse, summary="ARIMA Forecast")
def forecast_arima(body: ARIMARequest, _user: str = Depends(_require_auth)) -> ForecastResponse:
    dates, values = _load_series(body.metric, body.granularity)
    logger.info("ARIMA: metric=%s, granularity=%s, periods=%d, user=%s",
                body.metric, body.granularity, body.periods, _user)
    try:
        forecaster = ARIMAForecaster(granularity=body.granularity, seasonal=body.seasonal,
                                     max_p=body.max_p, max_d=body.max_d, max_q=body.max_q)
        result = forecaster.fit_predict(dates, values, body.periods)
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"statsmodels not installed: {exc}")
    except Exception as exc:
        logger.exception("ARIMA failed")
        raise HTTPException(status_code=500, detail=f"ARIMA forecasting failed: {exc}")
    return _build_response(result, body.metric, body.granularity, body.periods, dates, values)


@router.post("/prophet", response_model=ForecastResponse, summary="Prophet Forecast")
def forecast_prophet(body: ProphetRequest, _user: str = Depends(_require_auth)) -> ForecastResponse:
    dates, values = _load_series(body.metric, body.granularity)
    logger.info("Prophet: metric=%s, granularity=%s, periods=%d, user=%s",
                body.metric, body.granularity, body.periods, _user)
    try:
        forecaster = ProphetForecaster(granularity=body.granularity,
                                       country_holidays=body.country_holidays)
        result = forecaster.fit_predict(dates, values, body.periods)
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"prophet not installed: {exc}")
    except Exception as exc:
        logger.exception("Prophet failed")
        raise HTTPException(status_code=500, detail=f"Prophet forecasting failed: {exc}")
    return _build_response(result, body.metric, body.granularity, body.periods, dates, values)


@router.post("/xgboost", response_model=ForecastResponse, summary="XGBoost Forecast")
def forecast_xgboost(body: XGBoostRequest, _user: str = Depends(_require_auth)) -> ForecastResponse:
    dates, values = _load_series(body.metric, body.granularity)
    if len(values) <= body.n_lags:
        raise HTTPException(status_code=422,
                            detail=f"Not enough data ({len(values)}) for n_lags={body.n_lags}.")
    logger.info("XGBoost: metric=%s, granularity=%s, periods=%d, n_lags=%d, user=%s",
                body.metric, body.granularity, body.periods, body.n_lags, _user)
    try:
        forecaster = XGBoostForecaster(granularity=body.granularity, n_lags=body.n_lags)
        result = forecaster.fit_predict(dates, values, body.periods)
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"xgboost not installed: {exc}")
    except Exception as exc:
        logger.exception("XGBoost failed")
        raise HTTPException(status_code=500, detail=f"XGBoost forecasting failed: {exc}")
    return _build_response(result, body.metric, body.granularity, body.periods, dates, values)


@router.post("/lstm", response_model=ForecastResponse, summary="LSTM Neural Network Forecast")
def forecast_lstm(body: LSTMRequest, _user: str = Depends(_require_auth)) -> ForecastResponse:
    dates, values = _load_series(body.metric, body.granularity)
    if len(values) < body.seq_len + 1:
        raise HTTPException(status_code=422,
                            detail=f"Not enough data ({len(values)}) for seq_len={body.seq_len}.")
    logger.info("LSTM: metric=%s, granularity=%s, periods=%d, seq_len=%d, user=%s",
                body.metric, body.granularity, body.periods, body.seq_len, _user)
    try:
        forecaster = LSTMForecaster(granularity=body.granularity, seq_len=body.seq_len,
                                    hidden_size=body.hidden_size, epochs=body.epochs)
        result = forecaster.fit_predict(dates, values, body.periods)
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"torch not installed: {exc}")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.exception("LSTM failed")
        raise HTTPException(status_code=500, detail=f"LSTM forecasting failed: {exc}")
    return _build_response(result, body.metric, body.granularity, body.periods, dates, values)


_MODEL_FACTORIES = {
    "arima": lambda gran: ARIMAForecaster(granularity=gran),
    "prophet": lambda gran: ProphetForecaster(granularity=gran),
    "xgboost": lambda gran: XGBoostForecaster(granularity=gran),
    "lstm": lambda gran: LSTMForecaster(granularity=gran),
}
_VALID_ENSEMBLE_MODELS = list(_MODEL_FACTORIES.keys())


@router.post("/ensemble", response_model=ForecastResponse, summary="Ensemble Forecast (Multi-Model)")
def forecast_ensemble(body: EnsembleRequest, _user: str = Depends(_require_auth)) -> ForecastResponse:
    invalid = [m for m in body.models if m not in _VALID_ENSEMBLE_MODELS]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown model(s): {invalid}. Valid: {_VALID_ENSEMBLE_MODELS}")
    if not body.models:
        raise HTTPException(status_code=422, detail="At least one model required in 'models'.")

    if len(set(body.models)) != len(body.models):
        raise HTTPException(status_code=422, detail="Each model may be selected only once.")
    dates, values = _load_series(body.metric, body.granularity)
    if len(values) < 3:
        raise HTTPException(status_code=422, detail="At least three observations are required.")

    logger.info("Ensemble: metric=%s, granularity=%s, periods=%d, models=%s, user=%s",
                body.metric, body.granularity, body.periods, body.models, _user)

    members, skipped = [], []
    for name in body.models:
        try:
            members.append(_MODEL_FACTORIES[name](body.granularity))
        except Exception as exc:
            logger.warning("Skipping '%s': %s", name, exc)
            skipped.append(name)

    if not members:
        raise HTTPException(status_code=503,
                            detail=f"All models failed to initialize: {body.models}")

    try:
        forecaster = EnsembleForecaster(members=members, granularity=body.granularity)
        result = forecaster.fit_predict(dates, values, body.periods)
        if skipped:
            result.meta["skipped_models"] = skipped
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="No validated forecast is available.") from exc
    except Exception:
        logger.exception("Ensemble failed")
        raise HTTPException(status_code=500, detail="Ensemble forecasting failed.")

    return _build_response(result, body.metric, body.granularity, body.periods, dates, values)


