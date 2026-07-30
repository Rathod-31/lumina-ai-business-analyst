"""What-If scenario simulation.

Apply percentage/absolute changes to input drivers and recompute an outcome via
a supplied model function (or a linear driver model). Returns baseline vs
scenario with deltas. Pure-python, always available.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Optional


@dataclass
class ScenarioResult:
    baseline: float
    scenario: float
    delta: float
    pct_change: float
    drivers: Dict[str, float] = field(default_factory=dict)


class WhatIfSimulator:
    """model_fn maps a dict of drivers -> outcome. If none, uses weighted sum."""
    def __init__(self, model_fn: Optional[Callable[[Dict[str, float]], float]] = None,
                 weights: Optional[Dict[str, float]] = None) -> None:
        self.model_fn = model_fn
        self.weights = weights or {}

    def _outcome(self, drivers: Dict[str, float]) -> float:
        if self.model_fn:
            return float(self.model_fn(drivers))
        return float(sum(self.weights.get(k, 1.0) * v for k, v in drivers.items()))

    def simulate(self, baseline_drivers: Dict[str, float],
                 changes: Dict[str, float], pct: bool = True) -> ScenarioResult:
        base = self._outcome(baseline_drivers)
        scenario = dict(baseline_drivers)
        for k, ch in changes.items():
            if k not in scenario:
                continue
            scenario[k] = scenario[k] * (1 + ch / 100.0) if pct else scenario[k] + ch
        out = self._outcome(scenario)
        delta = out - base
        return ScenarioResult(baseline=round(base, 2), scenario=round(out, 2),
                              delta=round(delta, 2),
                              pct_change=round((delta / base * 100) if base else 0.0, 2),
                              drivers=scenario)
