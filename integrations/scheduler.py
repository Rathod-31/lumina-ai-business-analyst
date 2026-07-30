"""Lightweight job scheduler (Feature Track).

Register cron-like jobs; `due()` returns jobs whose interval has elapsed. Meant
to run inside a Celery beat / APScheduler loop in prod, but the registry logic
is self-contained and testable.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional


@dataclass
class Job:
    name: str
    fn: Callable[[], object]
    interval_seconds: float
    last_run: float = 0.0


class Scheduler:
    def __init__(self, time_fn: Optional[Callable[[], float]] = None) -> None:
        self._time = time_fn or time.monotonic
        self.jobs: Dict[str, Job] = {}

    def register(self, name: str, fn: Callable[[], object], interval_seconds: float) -> None:
        self.jobs[name] = Job(name, fn, interval_seconds, last_run=self._time())

    def due(self) -> List[str]:
        now = self._time()
        return [j.name for j in self.jobs.values() if now - j.last_run >= j.interval_seconds]

    def run_due(self) -> Dict[str, object]:
        now = self._time()
        out = {}
        for j in self.jobs.values():
            if now - j.last_run >= j.interval_seconds:
                out[j.name] = j.fn()
                j.last_run = now
        return out
