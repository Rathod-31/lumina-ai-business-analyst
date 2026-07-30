"""Memory (Phase 5.3): short-term (in-graph), long-term (persisted), manager."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional


class ShortTermMemory:
    """Rolling window of recent turns per session (LangGraph STM equivalent)."""
    def __init__(self, max_turns: int = 10) -> None:
        self.max_turns = max_turns
        self._store: Dict[str, Deque[dict]] = defaultdict(lambda: deque(maxlen=max_turns))

    def add(self, session_id: str, role: str, content: str) -> None:
        self._store[session_id].append({"role": role, "content": content})

    def history(self, session_id: str) -> List[dict]:
        return list(self._store[session_id])


class LongTermMemory:
    """Key/value facts persisted per session. Backend injectable (dict / Postgres)."""
    def __init__(self, backend: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        self.backend = backend if backend is not None else {}

    def remember(self, session_id: str, key: str, value: Any) -> None:
        self.backend.setdefault(session_id, {})[key] = value

    def recall(self, session_id: str, key: str) -> Optional[Any]:
        return self.backend.get(session_id, {}).get(key)

    def all(self, session_id: str) -> Dict[str, Any]:
        return dict(self.backend.get(session_id, {}))


class MemoryManager:
    def __init__(self, stm: Optional[ShortTermMemory] = None,
                 ltm: Optional[LongTermMemory] = None) -> None:
        self.stm = stm or ShortTermMemory()
        self.ltm = ltm or LongTermMemory()

    def record_turn(self, session_id: str, role: str, content: str) -> None:
        self.stm.add(session_id, role, content)

    def context(self, session_id: str) -> Dict[str, Any]:
        return {"history": self.stm.history(session_id), "facts": self.ltm.all(session_id)}
