"""Resilience / fallback layer.

FallbackExecutor runs a primary callable and, on any failure (exception or a
result failing an optional validator), transparently falls through an ordered
list of backups. This is the same pattern used for the LLM fallback chain,
generalized so every new component (forecasters, detectors, explainers,
integrations) degrades gracefully instead of breaking mid-run.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional, Tuple

log = logging.getLogger(__name__)


@dataclass
class FallbackExecutor:
    """Ordered [(name, fn), ...]; first success wins."""
    candidates: List[Tuple[str, Callable[..., Any]]]
    validator: Optional[Callable[[Any], bool]] = None
    trail: List[str] = field(default_factory=list)

    def run(self, *args, **kwargs) -> Any:
        self.trail = []
        last_err: Optional[Exception] = None
        for name, fn in self.candidates:
            try:
                result = fn(*args, **kwargs)
                if self.validator and not self.validator(result):
                    self.trail.append(f"{name}:invalid")
                    continue
                self.trail.append(f"{name}:ok")
                return result
            except Exception as e:  # noqa: BLE001
                last_err = e
                self.trail.append(f"{name}:{type(e).__name__}")
                log.warning("fallback: %s failed (%s), trying next", name, e)
                continue
        raise RuntimeError(f"All candidates failed. Trail: {self.trail}. Last: {last_err}")

    @property
    def used(self) -> Optional[str]:
        return next((t.split(":")[0] for t in self.trail if t.endswith(":ok")), None)


def with_fallback(*candidates: Tuple[str, Callable[..., Any]],
                  validator: Optional[Callable[[Any], bool]] = None) -> FallbackExecutor:
    return FallbackExecutor(list(candidates), validator=validator)
