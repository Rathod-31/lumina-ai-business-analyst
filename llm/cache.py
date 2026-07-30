"""Semantic (embedding-based) response cache (Phase 2.11).

Unlike a key-exact cache, this returns a stored answer when a new question is
*semantically* close to a previous one (cosine similarity >= threshold). The
embedding function is injected so it works with any backend (Ollama BGE in prod,
a deterministic stub in tests) and stays offline-testable.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

EmbedFn = Callable[[str], Sequence[float]]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


@dataclass
class _Entry:
    question: str
    embedding: Sequence[float]
    response: object


@dataclass
class SemanticCache:
    embed_fn: EmbedFn
    threshold: float = 0.92
    max_size: int = 1000
    _entries: List[_Entry] = field(default_factory=list)
    hits: int = 0
    misses: int = 0

    def get(self, question: str) -> Optional[object]:
        emb = self.embed_fn(question)
        best, best_sim = None, -1.0
        for e in self._entries:
            sim = cosine(emb, e.embedding)
            if sim > best_sim:
                best, best_sim = e, sim
        if best is not None and best_sim >= self.threshold:
            self.hits += 1
            return best.response
        self.misses += 1
        return None

    def set(self, question: str, response: object) -> None:
        emb = self.embed_fn(question)
        self._entries.append(_Entry(question, emb, response))
        if len(self._entries) > self.max_size:
            self._entries.pop(0)  # simple FIFO eviction

    def lookup_with_score(self, question: str) -> Tuple[Optional[object], float]:
        emb = self.embed_fn(question)
        best, best_sim = None, -1.0
        for e in self._entries:
            sim = cosine(emb, e.embedding)
            if sim > best_sim:
                best, best_sim = e, sim
        hit = best is not None and best_sim >= self.threshold
        return (best.response if hit else None), best_sim

    def __len__(self) -> int:
        return len(self._entries)
