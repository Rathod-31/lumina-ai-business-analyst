"""Ensemble forecaster (6A.6).

Combines member forecasts with weights inversely proportional to each member's
validation RMSE (holdout on the tail of the series). Returns a combined
forecast + confidence band + per-model breakdown. Members are injected so the
ensemble is testable with light or stub forecasters.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from analytics.forecasting.base import BaseForecaster, ForecastPoint, ForecastResult


class EnsembleForecaster(BaseForecaster):
    name = "ensemble"

    def __init__(self, members: List[BaseForecaster], granularity: str = "daily",
                 val_fraction: float = 0.2) -> None:
        super().__init__(granularity)
        if not members:
            raise ValueError("ensemble needs >=1 member")
        self.members = members
        self.val_fraction = val_fraction
        self.weights: Dict[str, float] = {}
        self._dates: List[str] = []
        self._values: List[float] = []

    def fit(self, dates: Sequence[str], values: Sequence[float]):
        self._dates, self._values = list(dates), list(map(float, values))
        n = len(self._values)
        cut = max(2, int(n * (1 - self.val_fraction)))
        train_v, val_v = self._values[:cut], self._values[cut:]
        train_d = self._dates[:cut]
        rmses = {}
        for m in self.members:
            try:
                res = m.fit(train_d, train_v).predict(len(val_v) or 1)
                pred = [p.yhat for p in res.points][:len(val_v)]
                rmses[m.name] = BaseForecaster.rmse(val_v, pred) if val_v else 1.0
            except Exception:
                rmses[m.name] = float("inf")
        # inverse-RMSE weights (skip failed members)
        inv = {k: (1.0 / v if v not in (0, float("inf")) else 0.0) for k, v in rmses.items()}
        total = sum(inv.values()) or 1.0
        self.weights = {k: v / total for k, v in inv.items()}
        self._val_rmse = rmses
        # refit members on full series
        for m in self.members:
            try:
                m.fit(self._dates, self._values)
            except Exception:
                pass
        return self

    def predict(self, periods: int) -> ForecastResult:
        breakdown: Dict[str, ForecastResult] = {}
        for m in self.members:
            try:
                breakdown[m.name] = m.predict(periods)
            except Exception:
                continue
        points: List[ForecastPoint] = []
        for i in range(periods):
            wy = wl = wu = wsum = 0.0
            for name, res in breakdown.items():
                if i < len(res.points):
                    w = self.weights.get(name, 0.0)
                    p = res.points[i]
                    wy += w * p.yhat; wl += w * p.yhat_lower; wu += w * p.yhat_upper; wsum += w
            if wsum == 0:
                wsum = 1.0
            points.append(ForecastPoint(f"t+{i+1}", wy / wsum, wl / wsum, wu / wsum))
        return ForecastResult(model=self.name, points=points,
                              meta={"weights": self.weights, "val_rmse": getattr(self, "_val_rmse", {}),
                                    "members": list(breakdown)})
