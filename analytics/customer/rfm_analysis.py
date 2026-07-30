"""RFM analysis (6A.7).

Recency (days since last purchase), Frequency (orders), Monetary (spend) per
customer, quintile-scored 1-5, composite RFM, segment labels, persisted to
rfm_scores. Reads via a DatabaseConnector (SQLite/Postgres).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional

import pandas as pd

SEGMENTS = ["Champions", "Loyal", "Potential", "New", "At Risk", "Lost"]


def _label(r: int, f: int, m: int) -> str:
    if r >= 4 and f >= 4 and m >= 4:
        return "Champions"
    if f >= 4 and m >= 3:
        return "Loyal"
    if r >= 4 and f <= 2:
        return "New"
    if r >= 3 and (f >= 3 or m >= 3):
        return "Potential"
    if r <= 2 and f >= 3:
        return "At Risk"
    return "Lost"


@dataclass
class RFMAnalyzer:
    connector: Any

    def compute(self, as_of: Optional[date] = None) -> pd.DataFrame:
        as_of = as_of or date.today()
        rows = self.connector.execute(
            "SELECT customer_id, sale_date, revenue FROM sales")
        df = pd.DataFrame(rows)
        if df.empty:
            return df
        df["sale_date"] = pd.to_datetime(df["sale_date"])
        asof = pd.Timestamp(as_of)
        g = df.groupby("customer_id").agg(
            recency=("sale_date", lambda s: (asof - s.max()).days),
            frequency=("sale_date", "count"),
            monetary=("revenue", "sum"),
        ).reset_index()

        # quintile scores 1-5 (recency reversed: recent => high)
        def q(series, reverse=False):
            try:
                labels = list(range(1, 6))
                if reverse:
                    labels = labels[::-1]
                return pd.qcut(series.rank(method="first"), 5, labels=labels).astype(int)
            except Exception:
                return pd.Series([3] * len(series), index=series.index)

        g["r_score"] = q(g["recency"], reverse=True)
        g["f_score"] = q(g["frequency"])
        g["m_score"] = q(g["monetary"])
        g["rfm_score"] = g["r_score"] + g["f_score"] + g["m_score"]
        g["segment"] = g.apply(lambda x: _label(x["r_score"], x["f_score"], x["m_score"]), axis=1)
        return g

    def save(self, df: pd.DataFrame, session_factory) -> int:
        from analytics.customer.db_models import RfmScore
        from database.models import Base
        Base.metadata.create_all(session_factory.kw["bind"])
        with session_factory() as s:
            s.query(RfmScore).delete()
            for r in df.itertuples():
                s.add(RfmScore(customer_id=int(r.customer_id), recency=int(r.recency),
                               frequency=int(r.frequency), monetary=float(r.monetary),
                               r_score=int(r.r_score), f_score=int(r.f_score), m_score=int(r.m_score),
                               rfm_score=int(r.rfm_score), segment=r.segment))
            s.commit()
        return len(df)
