"""Explainable AI with fallback.

Feature attributions via SHAP when available, otherwise permutation importance
(sklearn), otherwise the model's native feature_importances_ / coefficients.
Never hard-fails.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence

from analytics.resilience import FallbackExecutor


@dataclass
class Explanation:
    method: str
    importances: Dict[str, float] = field(default_factory=dict)

    def top(self, n: int = 5) -> List[tuple]:
        return sorted(self.importances.items(), key=lambda kv: abs(kv[1]), reverse=True)[:n]


class ModelExplainer:
    def __init__(self, model: Any, feature_names: Sequence[str]) -> None:
        self.model = model
        self.features = list(feature_names)
        self._exec = FallbackExecutor([
            ("shap", self._shap),
            ("permutation", self._permutation),
            ("native", self._native),
        ], validator=lambda e: isinstance(e, Explanation) and bool(e.importances))

    def explain(self, X, y=None) -> Explanation:
        return self._exec.run(X, y)

    def _shap(self, X, y=None) -> Explanation:
        import numpy as np
        import shap  # lazy; heavy
        expl = shap.Explainer(self.model, X)
        vals = expl(X).values
        mean_abs = np.abs(vals).mean(axis=0)
        return Explanation("shap", {f: float(mean_abs[i]) for i, f in enumerate(self.features)})

    def _permutation(self, X, y=None) -> Explanation:
        from sklearn.inspection import permutation_importance
        if y is None:
            raise ValueError("permutation importance needs y")
        r = permutation_importance(self.model, X, y, n_repeats=5, random_state=42)
        return Explanation("permutation",
                           {f: float(r.importances_mean[i]) for i, f in enumerate(self.features)})

    def _native(self, X, y=None) -> Explanation:
        imp = getattr(self.model, "feature_importances_", None)
        if imp is None:
            coef = getattr(self.model, "coef_", None)
            if coef is None:
                raise ValueError("model exposes no importances/coef")
            imp = abs(coef).ravel()
        return Explanation("native", {f: float(imp[i]) for i, f in enumerate(self.features)})

    @property
    def trail(self) -> List[str]:
        return self._exec.trail
