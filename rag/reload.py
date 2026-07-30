"""Incremental reload (Phase 3.12) + RAG token streaming (Phase 3.13)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator, List, Set

from rag.types import Document


@dataclass
class IncrementalReloader:
    """Skip documents already indexed (by content hash); index only new/changed."""
    seen_hashes: Set[str] = field(default_factory=set)

    def filter_new(self, docs: Iterable[Document]) -> List[Document]:
        new = []
        for d in docs:
            h = d.doc_hash
            if h in self.seen_hashes:
                continue
            self.seen_hashes.add(h)
            new.append(d)
        return new

    def mark_indexed(self, docs: Iterable[Document]) -> None:
        for d in docs:
            self.seen_hashes.add(d.doc_hash)


def stream_rag_tokens(token_source: Iterable[str],
                      on_token: Callable[[str], None] | None = None) -> Iterator[str]:
    """Yield RAG answer tokens as they arrive (wraps an LLM stream generator)."""
    for tok in token_source:
        if not tok:
            continue
        if on_token:
            on_token(tok)
        yield tok
