"""Abstract base for vector stores (Qdrant/Chroma/FAISS impls in Phase 3.5)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence


@dataclass
class VectorRecord:
    id: str
    vector: Sequence[float]
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    id: str
    text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)


class VectorStoreBase(ABC):
    """Uniform interface for vector stores."""

    @abstractmethod
    def upsert(self, records: List[VectorRecord]) -> None:
        """Insert or update vector records."""

    @abstractmethod
    def search(
        self, vector: Sequence[float], top_k: int = 5,
        filters: Dict[str, Any] | None = None,
    ) -> List[SearchResult]:
        """Return the top_k most similar records."""

    @abstractmethod
    def delete(self, ids: List[str]) -> None:
        """Delete records by id."""

    @abstractmethod
    def health(self) -> bool:
        """Return True if the store is reachable/usable."""
