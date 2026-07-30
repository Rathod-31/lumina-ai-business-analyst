"""Anomaly detection with built-in fallback (Feature Track).

Three methods, tried in order via the resilience layer so detection never hard-
fails: IsolationForest (sklearn) -> Z-score -> IQR. Each returns indices +
scores of anomalous points.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import List, Sequence

from analytics.resilience import FallbackExecutor


@dataclass
class AnomalyResult:
    method: str
    anomaly_indices: List[int] = field(default_factory=list)
    values: List[float] = field(default_factory=list)
    scores: List[float] = field(default_factory=list)


def _zscore(series: Sequence[float], threshold: float = 2.0) -> AnomalyResult:
    if len(series) < 2:
        return AnomalyResult("zscore")
    mean = statistics.mean(series); sd = statistics.pstdev(series) or 1e-9
    idx, vals, scores = [], [], []
    for i, v in enumerate(series):
        z = abs(v - mean) / sd
        if z > threshold:
            idx.append(i); vals.append(v); scores.append(round(z, 3))
    return AnomalyResult("zscore", idx, vals, scores)


def _iqr(series: Sequence[float], k: float = 1.5) -> AnomalyResult:
    s = sorted(series)
    n = len(s)
    if n < 4:
        return AnomalyResult("iqr")
    q1 = s[n // 4]; q3 = s[(3 * n) // 4]; iqr = (q3 - q1) or 1e-9
    lo, hi = q1 - k * iqr, q3 + k * iqr
    idx, vals, scores = [], [], []
    for i, v in enumerate(series):
        if v < lo or v > hi:
            idx.append(i); vals.append(v)
            scores.append(round(max(lo - v, v - hi) / iqr, 3))
    return AnomalyResult("iqr", idx, vals, scores)


def _isolation_forest(series: Sequence[float], contamination: float = 0.1) -> AnomalyResult:
    from sklearn.ensemble import IsolationForest  # may be absent -> fallback
    X = [[v] for v in series]
    clf = IsolationForest(contamination=contamination, random_state=42)
    pred = clf.fit_predict(X)
    scores = clf.score_samples(X)
    idx = [i for i, p in enumerate(pred) if p == -1]
    return AnomalyResult("isolation_forest", idx, [series[i] for i in idx],
                         [round(float(-scores[i]), 3) for i in idx])


class AnomalyDetector:
    def __init__(self, threshold: float = 2.0) -> None:
        self.threshold = threshold
        self._exec = FallbackExecutor([
            ("isolation_forest", _isolation_forest),
            ("zscore", lambda s: _zscore(s, self.threshold)),
            ("iqr", _iqr),
        ], validator=lambda r: isinstance(r, AnomalyResult))

    def detect(self, series: Sequence[float]) -> AnomalyResult:
        return self._exec.run(list(series))

    @property
    def method_trail(self) -> List[str]:
        return self._exec.trail
