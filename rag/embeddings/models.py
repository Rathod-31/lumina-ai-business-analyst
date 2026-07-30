"""Embedding models + fallback manager (Phase 3.4).

Concrete SentenceTransformerEmbedding wraps any sentence-transformers model
(lazy import). EmbeddingManager tries a preference chain:
    BGE-large -> BGE-small -> E5-base -> MiniLM
falling through to the next model if one is unavailable/errors. All models
implement EmbeddingModelBase from Phase 1.10.
"""
from __future__ import annotations

from typing import List, Optional, Sequence

from rag.embeddings.base import EmbeddingModelBase

# Default fallback ladder (name -> HF model id, dimension).
DEFAULT_CHAIN = [
    ("BGE-large", "BAAI/bge-large-en-v1.5", 1024),
    ("BGE-small", "BAAI/bge-small-en-v1.5", 384),
    ("E5-base", "intfloat/e5-base-v2", 768),
    ("MiniLM", "sentence-transformers/all-MiniLM-L6-v2", 384),
]


class SentenceTransformerEmbedding(EmbeddingModelBase):
    def __init__(self, model_id: str, dim: int) -> None:
        self.model_id = model_id
        self._dim = dim
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # lazy
            self._model = SentenceTransformer(self.model_id)
        return self._model

    @property
    def dimension(self) -> int:
        return self._dim

    def embed_query(self, text: str) -> List[float]:
        return self._load().encode([text], normalize_embeddings=True)[0].tolist()

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [v.tolist() for v in self._load().encode(list(texts), normalize_embeddings=True)]


class EmbeddingManager(EmbeddingModelBase):
    """Fallback wrapper around an ordered list of embedding models."""

    def __init__(self, models: Optional[Sequence[EmbeddingModelBase]] = None) -> None:
        if models is None:
            models = [SentenceTransformerEmbedding(mid, dim) for _, mid, dim in DEFAULT_CHAIN]
        if not models:
            raise ValueError("EmbeddingManager needs at least one model")
        self.models = list(models)
        self.active_index = 0
        self.fallback_log: List[str] = []

    @property
    def active(self) -> EmbeddingModelBase:
        return self.models[self.active_index]

    @property
    def dimension(self) -> int:
        return self.active.dimension

    def _try(self, fn_name: str, *args):
        self.fallback_log = []
        last = None
        for i, m in enumerate(self.models):
            try:
                result = getattr(m, fn_name)(*args)
                self.active_index = i
                self.fallback_log.append(f"{type(m).__name__}:{getattr(m,'model_id','?')}:ok")
                return result
            except Exception as e:  # noqa: BLE001
                last = e
                self.fallback_log.append(f"{getattr(m,'model_id', type(m).__name__)}:fail")
                continue
        raise RuntimeError(f"All embedding models failed ({fn_name}). Last: {last}")

    def embed_query(self, text: str) -> List[float]:
        return self._try("embed_query", text)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._try("embed_documents", texts)
