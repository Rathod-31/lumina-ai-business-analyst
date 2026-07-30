"""Causal AI (lightweight, with fallback).

Estimates the average treatment effect (ATE) of a binary treatment on an
outcome. Tries DoWhy/EconML when available; otherwise falls back to
regression-adjusted difference-in-means (backdoor adjustment on provided
covariates). Never hard-fails.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Sequence

from analytics.resilience import FallbackExecutor


@dataclass
class CausalEstimate:
    method: str
    ate: float
    note: str = ""


class CausalEstimator:
    def __init__(self) -> None:
        self._exec = FallbackExecutor([
            ("dowhy", self._dowhy),
            ("regression_adjustment", self._regression),
            ("diff_in_means", self._diff_in_means),
        ], validator=lambda e: isinstance(e, CausalEstimate))

    def estimate(self, treatment: Sequence[int], outcome: Sequence[float],
                 covariates: Optional[List[Sequence[float]]] = None) -> CausalEstimate:
        return self._exec.run(list(treatment), list(outcome), covariates)

    def _dowhy(self, t, y, cov) -> CausalEstimate:
        import pandas as pd
        from dowhy import CausalModel  # lazy, heavy
        data = {"t": t, "y": y}
        conf = []
        if cov:
            for i, c in enumerate(cov):
                data[f"x{i}"] = c; conf.append(f"x{i}")
        df = pd.DataFrame(data)
        m = CausalModel(data=df, treatment="t", outcome="y", common_causes=conf or None)
        est = m.estimate_effect(m.identify_effect(), method_name="backdoor.linear_regression")
        return CausalEstimate("dowhy", float(est.value))

    def _regression(self, t, y, cov) -> CausalEstimate:
        from sklearn.linear_model import LinearRegression
        if not cov:
            raise ValueError("no covariates for adjustment")
        X = [[t[i]] + [c[i] for c in cov] for i in range(len(t))]
        reg = LinearRegression().fit(X, y)
        return CausalEstimate("regression_adjustment", float(reg.coef_[0]),
                              "treatment coefficient, covariate-adjusted")

    def _diff_in_means(self, t, y, cov) -> CausalEstimate:
        treated = [y[i] for i in range(len(t)) if t[i] == 1]
        control = [y[i] for i in range(len(t)) if t[i] == 0]
        if not treated or not control:
            raise ValueError("need both treated and control groups")
        ate = sum(treated) / len(treated) - sum(control) / len(control)
        return CausalEstimate("diff_in_means", float(ate))

    @property
    def trail(self):
        return self._exec.trail
