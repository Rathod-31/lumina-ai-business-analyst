"""Regression cases for validation weighting and missing ensemble predictions."""
import math

import pytest

from analytics.forecasting.base import ForecastPoint, ForecastResult
from analytics.forecasting.ensemble_forecaster import EnsembleForecaster


class Constant:
    def __init__(self, name, value, failure=None):
        self.name = name
        self.value = value
        self.failure = failure

    def fit(self, dates, values):
        self.full = len(values) == 10
        if self.full and self.failure == "refit":
            raise ValueError("refit failed")
        return self

    def predict(self, periods):
        if self.full and self.failure == "predict":
            raise ValueError("forecast unavailable")
        if self.failure == "short":
            periods -= 1
        v = self.value
        return ForecastResult(self.name, [ForecastPoint(str(i), v, v, v) for i in range(periods)])


def fitted(*members):
    dates = [f"2026-01-{d:02}" for d in range(1, 11)]
    return EnsembleForecaster(list(members)).fit(dates, [100] * 10)


def test_perfect_model_beats_inaccurate_model():
    model = fitted(Constant("perfect", 100), Constant("off", 80))
    assert model.weights == {"perfect": 1, "off": 0}
    assert model.predict(1).points[0].yhat == 100


def test_perfect_tie_splits_weight():
    model = fitted(Constant("first", 100), Constant("second", 100))
    assert model.weights == {"first": 0.5, "second": 0.5}
    assert model.predict(1).points[0].yhat == 100


def test_single_perfect_model_does_not_produce_zero():
    assert fitted(Constant("only", 100)).predict(1).points[0].yhat == 100


def test_inverse_rmse_for_positive_errors():
    model = fitted(Constant("near", 90), Constant("far", 120))
    assert model.weights == pytest.approx({"near": 2/3, "far": 1/3})
    assert model.predict(1).points[0].yhat == pytest.approx(100)


@pytest.mark.parametrize("bad", [
    Constant("bad", math.nan),
    Constant("bad", 100, "short"),
    Constant("bad", 100, "refit"),
])
def test_invalid_member_excluded(bad):
    model = fitted(bad, Constant("ok", 90))
    assert model.weights == {"bad": 0, "ok": 1}
    assert model.predict(1).points[0].yhat == 90


def test_no_reliable_members_is_not_a_zero_forecast():
    with pytest.raises(ValueError):
        fitted(Constant("bad", 90, "refit")).predict(1)


def test_unavailable_perfect_member_falls_back_to_valid_member():
    result = fitted(Constant("perfect", 100, "predict"), Constant("ok", 90)).predict(1)
    assert result.points[0].yhat == 90
    assert result.meta["weights"]["ok"] == 1


def test_all_models_unavailable_at_prediction():
    with pytest.raises(ValueError, match="No validated model"):
        fitted(Constant("lost", 100, "predict")).predict(1)


def test_failed_validation_is_serializable():
    import json

    result = fitted(Constant("bad", math.nan), Constant("ok", 100)).predict(1)
    assert result.meta["val_rmse"]["bad"] is None
    json.dumps(result.as_dict(), allow_nan=False)


def test_failed_retraining_invalidates_prior_fit():
    model = fitted(Constant("only", 100))
    with pytest.raises(ValueError):
        model.fit(["a", "b"], [1, 2])
    with pytest.raises(ValueError):
        model.predict(1)


@pytest.mark.parametrize(("models", "count", "expected"), [
    (["arima", "arima"], 10, 422),
    (["arima"], 2, 422),
    (["arima"], 10, 503),
])
def test_ensemble_route_reports_unusable_forecast(monkeypatch, models, count, expected):
    from api.routes import forecasting as route

    monkeypatch.setattr(route, "_load_series", lambda *_: (list(map(str, range(count))), [100] * count))
    monkeypatch.setitem(route._MODEL_FACTORIES, "arima", lambda _: Constant("arima", 100, "predict"))
    with pytest.raises(route.HTTPException) as failure:
        route.forecast_ensemble(route.EnsembleRequest(models=models), "analyst")
    assert failure.value.status_code == expected
