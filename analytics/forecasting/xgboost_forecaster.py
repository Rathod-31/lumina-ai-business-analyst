"""XGBoost forecaster (6A.4).

Feature engineering: lag features, rolling stats, and month/quarter/day-of-week
encodings. Recursive multi-step prediction.
"""
from __future__ import annotations

from typing import List, Sequence

from analytics.forecasting.base import BaseForecaster, ForecastPoint, ForecastResult


class XGBoostForecaster(BaseForecaster):
    name = "xgboost"

    def __init__(self, granularity: str = "daily", n_lags: int = 7) -> None:
        super().__init__(granularity)
        self.n_lags = n_lags
        self._model = None
        self._history: List[float] = []

    def _features(self, series: List[float], idx: int) -> List[float]:
        lags = [series[idx - k] if idx - k >= 0 else 0.0 for k in range(1, self.n_lags + 1)]
        window = series[max(0, idx - self.n_lags):idx] or [0.0]
        roll_mean = sum(window) / len(window)
        roll_max, roll_min = max(window), min(window)
        # calendar encodings (synthetic index-based)
        month = (idx % 12) + 1
        quarter = (month - 1) // 3 + 1
        dow = idx % 7
        return lags + [roll_mean, roll_max, roll_min, month, quarter, dow]

    def fit(self, dates: Sequence[str], values: Sequence[float]):
        from xgboost import XGBRegressor
        y = list(map(float, values))
        X, target = [], []
        for i in range(self.n_lags, len(y)):
            X.append(self._features(y, i)); target.append(y[i])
        self._model = XGBRegressor(n_estimators=100, max_depth=3, learning_rate=0.1, verbosity=0)
        self._model.fit(X, target)
        self._history = y
        return self

    def predict(self, periods: int) -> ForecastResult:
        if self._model is None:
            raise RuntimeError("call fit() first")
        series = list(self._history)
        # residual std for a naive confidence band
        import statistics
        resid = statistics.pstdev(series) if len(series) > 1 else 0.0
        points = []
        for i in range(periods):
            feats = self._features(series, len(series))
            yhat = float(self._model.predict([feats])[0])
            series.append(yhat)
            points.append(ForecastPoint(f"t+{i+1}", yhat, yhat - resid, yhat + resid))
        return ForecastResult(model=self.name, points=points, meta={"n_lags": self.n_lags})
