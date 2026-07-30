"""Prophet forecaster (6A.2). Lazy import of `prophet`.

Fits on a sales time series and returns ds/yhat/yhat_lower/yhat_upper, supports
daily/weekly/monthly granularity and Indian holiday effects.
"""
from __future__ import annotations

from typing import List, Sequence

from analytics.forecasting.base import BaseForecaster, ForecastPoint, ForecastResult

_FREQ = {"daily": "D", "weekly": "W", "monthly": "MS"}


class ProphetForecaster(BaseForecaster):
    name = "prophet"

    def __init__(self, granularity: str = "daily", country_holidays: str = "IN") -> None:
        super().__init__(granularity)
        self.country_holidays = country_holidays
        self._model = None
        self._dates: List[str] = []

    def fit(self, dates: Sequence[str], values: Sequence[float]):
        import pandas as pd
        from prophet import Prophet  # lazy
        df = pd.DataFrame({"ds": pd.to_datetime(list(dates)), "y": list(values)})
        m = Prophet(interval_width=0.8)
        if self.country_holidays:
            m.add_country_holidays(country_name=self.country_holidays)
        m.fit(df)
        self._model = m
        self._dates = list(dates)
        return self

    def predict(self, periods: int) -> ForecastResult:
        if self._model is None:
            raise RuntimeError("call fit() first")
        future = self._model.make_future_dataframe(periods=periods, freq=_FREQ[self.granularity])
        fc = self._model.predict(future).tail(periods)
        points = [ForecastPoint(str(r.ds.date()), float(r.yhat),
                                float(r.yhat_lower), float(r.yhat_upper))
                  for r in fc.itertuples()]
        return ForecastResult(model=self.name, points=points,
                              meta={"granularity": self.granularity, "holidays": self.country_holidays})
