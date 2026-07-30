"""Shared RAG data types."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Document:
    """A loaded source document (pre-chunking)."""
    content: str
    source: str
    source_type: str  # pdf | web | csv | sql
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def doc_hash(self) -> str:
        return hashlib.sha256((self.source + self.content).encode("utf-8")).hexdigest()


@dataclass
class Chunk:
    """A chunk of a document, ready to embed."""
    text: str
    source: str
    chunk_id: str
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetrievedChunk:
    text: str
    source: str
    chunk_id: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)
