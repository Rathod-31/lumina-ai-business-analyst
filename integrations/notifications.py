"""Notification & alert system with channel fallback.

NotificationManager sends through a preferred channel and falls back to the next
(and finally to an in-memory log sink) so alerts are never lost. AlertEngine
evaluates threshold rules against metrics and fires notifications.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from analytics.resilience import FallbackExecutor


class LogSink:
    name = "log"
    def __init__(self) -> None:
        self.messages: List[dict] = []
    def send(self, subject: str, body: str, **kw) -> dict:
        rec = {"channel": "log", "subject": subject, "body": body}
        self.messages.append(rec)
        return rec


class EmailChannel:
    name = "email"
    def __init__(self, sender: Optional[Callable[[str, str], Any]] = None) -> None:
        self.sender = sender
    def send(self, subject: str, body: str, **kw) -> dict:
        if not self.sender:
            raise RuntimeError("no email backend")
        self.sender(subject, body)
        return {"channel": "email", "subject": subject}


class NotificationManager:
    def __init__(self, channels: Optional[List[Any]] = None) -> None:
        self.log_sink = LogSink()
        self.channels = (channels or []) + [self.log_sink]  # log is always last

    def notify(self, subject: str, body: str, **kw) -> dict:
        ex = FallbackExecutor([(c.name, (lambda ch: lambda: ch.send(subject, body, **kw))(c))
                               for c in self.channels])
        return ex.run()


@dataclass
class AlertRule:
    name: str
    metric: str
    op: str            # "gt" | "lt" | "eq"
    threshold: float

    def triggered(self, value: float) -> bool:
        return {"gt": value > self.threshold, "lt": value < self.threshold,
                "eq": value == self.threshold}.get(self.op, False)


class AlertEngine:
    def __init__(self, notifier: NotificationManager, rules: Optional[List[AlertRule]] = None) -> None:
        self.notifier = notifier
        self.rules = rules or []

    def evaluate(self, metrics: Dict[str, float]) -> List[dict]:
        fired = []
        for rule in self.rules:
            if rule.metric in metrics and rule.triggered(metrics[rule.metric]):
                res = self.notifier.notify(f"ALERT: {rule.name}",
                                           f"{rule.metric}={metrics[rule.metric]} {rule.op} {rule.threshold}")
                fired.append({"rule": rule.name, "delivery": res})
        return fired
