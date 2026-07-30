"""Token budget manager (Phase 2.8).

Tracks token consumption per session and per model, and refuses spends that
would exceed a configured cap. Token counting uses tiktoken when available and
falls back to a ~4-chars-per-token heuristic (works offline).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict


def count_tokens(text: str, model: str = "gpt-3.5-turbo") -> int:
    """Best-effort token count. Never raises; heuristic fallback offline."""
    if not text:
        return 0
    try:
        import tiktoken
        try:
            enc = tiktoken.encoding_for_model(model)
        except Exception:
            enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return max(1, len(text) // 4)


@dataclass
class BudgetExceeded(Exception):
    scope: str
    used: int
    limit: int
    requested: int

    def __str__(self) -> str:  # pragma: no cover - trivial
        return (f"{self.scope} budget exceeded: used {self.used} + "
                f"{self.requested} > limit {self.limit}")


@dataclass
class TokenBudgetManager:
    session_limit: int = 100_000
    model_limits: Dict[str, int] = field(default_factory=dict)
    default_model_limit: int = 1_000_000

    _session_used: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    _model_used: Dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def model_limit(self, model: str) -> int:
        return self.model_limits.get(model, self.default_model_limit)

    def can_spend(self, session_id: str, model: str, tokens: int) -> bool:
        if self._session_used[session_id] + tokens > self.session_limit:
            return False
        if self._model_used[model] + tokens > self.model_limit(model):
            return False
        return True

    def record(self, session_id: str, model: str, tokens: int) -> None:
        """Record a spend, raising BudgetExceeded if it would breach a cap."""
        if self._session_used[session_id] + tokens > self.session_limit:
            raise BudgetExceeded("session", self._session_used[session_id],
                                 self.session_limit, tokens)
        if self._model_used[model] + tokens > self.model_limit(model):
            raise BudgetExceeded("model", self._model_used[model],
                                 self.model_limit(model), tokens)
        self._session_used[session_id] += tokens
        self._model_used[model] += tokens

    def session_used(self, session_id: str) -> int:
        return self._session_used[session_id]

    def model_used(self, model: str) -> int:
        return self._model_used[model]

    def reset(self) -> None:
        self._session_used.clear()
        self._model_used.clear()
