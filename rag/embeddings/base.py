"""Abstract base for embedding models (BGE/E5/MiniLM impls in Phase 3.4)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List


class EmbeddingModelBase(ABC):
    """Uniform interface for text embedding models."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Embedding vector dimensionality."""

    @abstractmethod
    def embed_query(self, text: str) -> List[float]:
        """Embed a single query string."""

    @abstractmethod
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Embed a batch of documents."""
