"""Audit logging (4.7) + query cache (4.9).

AuditLogger records every query attempt (safe or blocked). QueryCache caches
SELECT results keyed by a hash of the SQL; backend is injectable (dict here,
Redis + query_cache table in prod).
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class AuditEntry:
    sql: str
    allowed: bool
    reason: str
    user: str
    ts: float = field(default_factory=time.time)


class AuditLogger:
    def __init__(self) -> None:
        self.entries: List[AuditEntry] = []

    def record(self, sql: str, allowed: bool, reason: str = "", user: str = "system") -> AuditEntry:
        e = AuditEntry(sql=sql, allowed=allowed, reason=reason, user=user)
        self.entries.append(e)
        return e

    def blocked(self) -> List[AuditEntry]:
        return [e for e in self.entries if not e.allowed]


class QueryCache:
    def __init__(self, backend: Optional[Dict[str, Any]] = None) -> None:
        self.backend = backend if backend is not None else {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(sql: str) -> str:
        return hashlib.sha256(sql.strip().lower().encode()).hexdigest()

    def get(self, sql: str) -> Optional[Any]:
        k = self.key(sql)
        if k in self.backend:
            self.hits += 1
            return self.backend[k]
        self.misses += 1
        return None

    def set(self, sql: str, result: Any) -> None:
        self.backend[self.key(sql)] = result
