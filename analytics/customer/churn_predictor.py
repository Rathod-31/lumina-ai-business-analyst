"""Churn prediction (6A.8).

Feature engineering from sales history (days_since_last_order, order_frequency,
avg_order_value, spend trend), an XGBoost classifier, probability output and a
threshold. When explicit churn labels are absent, a recency-based heuristic
label is derived for training (replace with real labels in production).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional

import pandas as pd


@dataclass
class ChurnPredictor:
    connector: Any
    churn_recency_days: int = 45     # heuristic label threshold when none provided
    threshold: float = 0.5

    def features(self, as_of: Optional[date] = None) -> pd.DataFrame:
        as_of = as_of or date.today()
        rows = self.connector.execute("SELECT customer_id, sale_date, revenue FROM sales")
        df = pd.DataFrame(rows)
        df["sale_date"] = pd.to_datetime(df["sale_date"])
        asof = pd.Timestamp(as_of)

        def _trend(s: pd.DataFrame) -> float:
            s = s.sort_values("sale_date")
            if len(s) < 2:
                return 0.0
            first_half = s.iloc[: len(s) // 2]["revenue"].mean()
            second_half = s.iloc[len(s) // 2:]["revenue"].mean()
            return float(second_half - first_half)

        feats = []
        for cid, g in df.groupby("customer_id"):
            span_days = max(1, (g["sale_date"].max() - g["sale_date"].min()).days)
            feats.append({
                "customer_id": cid,
                "days_since_last_order": (asof - g["sale_date"].max()).days,
                "order_frequency": len(g) / span_days,
                "avg_order_value": float(g["revenue"].mean()),
                "trend": _trend(g),
                "order_count": len(g),
            })
        return pd.DataFrame(feats)

    def fit_predict(self, as_of: Optional[date] = None,
                    labels: Optional[Dict[int, int]] = None) -> pd.DataFrame:
        from xgboost import XGBClassifier
        fdf = self.features(as_of)
        feat_cols = ["days_since_last_order", "order_frequency", "avg_order_value", "trend", "order_count"]
        X = fdf[feat_cols]
        if labels:
            y = fdf["customer_id"].map(labels).fillna(0).astype(int)
        else:
            y = (fdf["days_since_last_order"] > self.churn_recency_days).astype(int)
        # need both classes to train a classifier
        if y.nunique() < 2:
            fdf["churn_probability"] = y.astype(float)
        else:
            clf = XGBClassifier(n_estimators=80, max_depth=3, learning_rate=0.1, verbosity=0)
            clf.fit(X, y)
            fdf["churn_probability"] = clf.predict_proba(X)[:, 1]
        fdf["will_churn"] = (fdf["churn_probability"] >= self.threshold).astype(int)
        return fdf

    def save(self, df: pd.DataFrame, session_factory) -> int:
        from analytics.customer.db_models import ChurnPrediction
        from database.models import Base
        Base.metadata.create_all(session_factory.kw["bind"])
        with session_factory() as s:
            s.query(ChurnPrediction).delete()
            for r in df.itertuples():
                s.add(ChurnPrediction(customer_id=int(r.customer_id),
                                      churn_probability=float(r.churn_probability),
                                      will_churn=int(r.will_churn)))
            s.commit()
        return len(df)
