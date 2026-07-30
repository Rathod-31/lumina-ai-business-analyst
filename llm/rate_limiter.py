"""Rate-limit manager with multi API-key distribution (Phase 2.9).

Spreads requests across several API keys for one provider, enforces a
per-key per-minute limit with a sliding window, and puts a key on cooldown
when it reports a 429. ``acquire`` returns an available key or None.

A ``time_fn`` is injectable so tests are deterministic (no real sleeping).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional


@dataclass
class _KeyState:
    key: str
    calls: Deque[float] = field(default_factory=deque)
    cooldown_until: float = 0.0


class RateLimiter:
    def __init__(self, keys: List[str], per_minute: int = 100,
                 cooldown_seconds: float = 60.0,
                 time_fn: Callable[[], float] | None = None) -> None:
        if not keys:
            raise ValueError("RateLimiter needs at least one API key")
        import time as _time
        self.per_minute = per_minute
        self.cooldown_seconds = cooldown_seconds
        self._time = time_fn or _time.monotonic
        self._states: Dict[str, _KeyState] = {k: _KeyState(k) for k in keys}
        self._order: List[str] = list(keys)
        self._rr = 0

    def _prune(self, st: _KeyState, now: float) -> None:
        cutoff = now - 60.0
        while st.calls and st.calls[0] < cutoff:
            st.calls.popleft()

    def _available(self, st: _KeyState, now: float) -> bool:
        if now < st.cooldown_until:
            return False
        self._prune(st, now)
        return len(st.calls) < self.per_minute

    def acquire(self) -> Optional[str]:
        """Return an available key (round-robin) or None if all are saturated."""
        now = self._time()
        n = len(self._order)
        for i in range(n):
            key = self._order[(self._rr + i) % n]
            st = self._states[key]
            if self._available(st, now):
                st.calls.append(now)
                self._rr = (self._rr + i + 1) % n
                return key
        return None

    def report_rate_limited(self, key: str) -> None:
        """Mark a key as 429'd -> cooldown."""
        st = self._states.get(key)
        if st:
            st.cooldown_until = self._time() + self.cooldown_seconds

    def available_keys(self) -> int:
        now = self._time()
        return sum(1 for st in self._states.values() if self._available(st, now))
