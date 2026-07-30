"""Base forecaster interface (Feature Track 6A.1).

All forecasters take a time series and return a uniform ForecastResult so they
are interchangeable and combinable in the ensemble. Heavy libs (Prophet,
statsmodels, xgboost, torch) are imported lazily inside each concrete class.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Sequence


@dataclass
class ForecastPoint:
    ds: str              # ISO date / period label
    yhat: float
    yhat_lower: float
    yhat_upper: float


@dataclass
class ForecastResult:
    model: str
    points: List[ForecastPoint] = field(default_factory=list)
    rmse: Optional[float] = None
    meta: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"model": self.model, "rmse": self.rmse,
                "forecast": [p.__dict__ for p in self.points], "meta": self.meta}


class BaseForecaster(ABC):
    name = "base"

    def __init__(self, granularity: str = "daily") -> None:
        assert granularity in ("daily", "weekly", "monthly")
        self.granularity = granularity

    @abstractmethod
    def fit(self, dates: Sequence[str], values: Sequence[float]) -> "BaseForecaster":
        ...

    @abstractmethod
    def predict(self, periods: int) -> ForecastResult:
        ...

    def fit_predict(self, dates, values, periods: int) -> ForecastResult:
        return self.fit(dates, values).predict(periods)

    @staticmethod
    def rmse(actual: Sequence[float], pred: Sequence[float]) -> float:
        import math
        n = min(len(actual), len(pred))
        if n == 0:
            return float("inf")
        return math.sqrt(sum((actual[i] - pred[i]) ** 2 for i in range(n)) / n)
