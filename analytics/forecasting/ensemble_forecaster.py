"""Ensemble forecaster (6A.6).

Combines member forecasts with weights inversely proportional to each member's
validation RMSE (holdout on the tail of the series). Returns a combined
forecast + confidence band + per-model breakdown. Members are injected so the
ensemble is testable with light or stub forecasters.
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence

from analytics.forecasting.base import BaseForecaster, ForecastPoint, ForecastResult


class EnsembleForecaster(BaseForecaster):
    name = "ensemble"

    def __init__(self, members: List[BaseForecaster], granularity: str = "daily",
                 val_fraction: float = 0.2) -> None:
        super().__init__(granularity)
        if not members:
            raise ValueError("ensemble needs >=1 member")
        if len({m.name for m in members}) != len(members):
            raise ValueError("member names must be unique")
        if not 0 < val_fraction < 1:
            raise ValueError("val_fraction must be between zero and one")
        self.members = members
        self.val_fraction = val_fraction
        self.weights: Dict[str, float] = {}
        self._dates: List[str] = []
        self._values: List[float] = []

    def _weights(self, available):
        errors = {name: error for name, error in self._val_rmse.items()
                  if name in available and error is not None}
        if not errors:
            raise ValueError("No validated model available for this forecast")
        # Scaling by the smallest error avoids overflowing inverse weights.
        best = min(errors.values())
        scores = {key: (1.0 if err == 0 else best / err) for key, err in errors.items()}
        total = math.fsum(scores.values())
        return {m.name: scores.get(m.name, 0.0) / total for m in self.members}

    def fit(self, dates: Sequence[str], values: Sequence[float]):
        self.weights = {}
        self._val_rmse = {m.name: None for m in self.members}
        self._dates, self._values = list(dates), list(map(float, values))
        n = len(self._values)
        if len(self._dates) != n or n < 3 or not all(map(math.isfinite, self._values)):
            raise ValueError("Provide at least three dated, finite values")
        cut = min(n - 1, max(2, int(n * (1 - self.val_fraction))))
        train_v, val_v = self._values[:cut], self._values[cut:]
        for model in self.members:
            try:
                result = model.fit(self._dates[:cut], train_v).predict(len(val_v))
                if len(result.points) != len(val_v):
                    continue
                error = self.rmse(val_v, [p.yhat for p in result.points])
                if not math.isfinite(error):
                    continue
                model.fit(self._dates, self._values)
                self._val_rmse[model.name] = error
            except Exception:
                # Optional model dependencies or a failed fit exclude this member.
                continue
        self.weights = self._weights(self._val_rmse)
        return self

    def predict(self, periods: int) -> ForecastResult:
        if not self.weights or periods < 1:
            raise ValueError("Fit the ensemble first and request a positive horizon")
        breakdown: Dict[str, ForecastResult] = {}
        for model in self.members:
            if self._val_rmse[model.name] is None:
                continue
            try:
                result = model.predict(periods)
                if len(result.points) == periods and all(
                    math.isfinite(value) for p in result.points
                    for value in (p.yhat, p.yhat_lower, p.yhat_upper)
                ):
                    breakdown[model.name] = result
            except Exception:
                continue
        # Recompute for surviving models, even if a perfect member dropped out.
        weights = self._weights(breakdown)
        points = []
        for i in range(periods):
            values = [math.fsum(weights[name] * getattr(result.points[i], field)
                                for name, result in breakdown.items())
                      for field in ("yhat", "yhat_lower", "yhat_upper")]
            points.append(ForecastPoint(f"t+{i+1}", *values))
        return ForecastResult(model=self.name, points=points,
                              meta={"weights": weights, "val_rmse": self._val_rmse.copy(),
                                    "members": list(breakdown)})
