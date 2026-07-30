"""ARIMA/SARIMA forecaster (6A.3) using statsmodels.

Simple AIC-based order selection over a small grid, with confidence intervals.
"""
from __future__ import annotations

import itertools
from typing import List, Optional, Sequence, Tuple

from analytics.forecasting.base import BaseForecaster, ForecastPoint, ForecastResult


class ARIMAForecaster(BaseForecaster):
    name = "arima"

    def __init__(self, granularity: str = "daily", seasonal: bool = False,
                 max_p: int = 2, max_d: int = 2, max_q: int = 2) -> None:
        super().__init__(granularity)
        self.seasonal = seasonal
        self.max_p, self.max_d, self.max_q = max_p, max_d, max_q
        self._fit = None
        self._order: Optional[Tuple[int, int, int]] = None

    def _select_order(self, y):
        from statsmodels.tsa.arima.model import ARIMA
        best_aic, best = float("inf"), (1, 1, 1)
        for p, d, q in itertools.product(range(self.max_p + 1), range(self.max_d + 1), range(self.max_q + 1)):
            try:
                res = ARIMA(y, order=(p, d, q)).fit()
                if res.aic < best_aic:
                    best_aic, best = res.aic, (p, d, q)
            except Exception:
                continue
        return best

    def fit(self, dates: Sequence[str], values: Sequence[float]):
        from statsmodels.tsa.arima.model import ARIMA
        y = list(map(float, values))
        self._order = self._select_order(y)
        self._fit = ARIMA(y, order=self._order).fit()
        return self

    def predict(self, periods: int) -> ForecastResult:
        if self._fit is None:
            raise RuntimeError("call fit() first")
        fc = self._fit.get_forecast(steps=periods)
        mean = fc.predicted_mean
        ci = fc.conf_int(alpha=0.2)
        points = []
        for i in range(periods):
            lo, hi = float(ci[i][0]), float(ci[i][1])
            points.append(ForecastPoint(f"t+{i+1}", float(mean[i]), lo, hi))
        return ForecastResult(model=self.name, points=points, meta={"order": self._order})
