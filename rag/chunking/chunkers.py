"""Chunkers (Phase 3.3): fixed, recursive, semantic, token-aware.

All produce rag.types.Chunk objects with stable chunk_ids. The semantic chunker
takes an injectable embedding function so it is testable offline.
"""
from __future__ import annotations

import re
from typing import Callable, List, Sequence

from rag.types import Chunk, Document


def _mk_chunks(doc: Document, pieces: List[str], tag: str) -> List[Chunk]:
    out = []
    for i, p in enumerate(pieces):
        p = p.strip()
        if not p:
            continue
        out.append(Chunk(text=p, source=doc.source,
                         chunk_id=f"{doc.doc_hash[:8]}:{tag}:{i}",
                         metadata={**doc.metadata, "strategy": tag}))
    return out


class FixedChunker:
    """Fixed-size character windows with overlap."""
    def __init__(self, size: int = 500, overlap: int = 50) -> None:
        assert size > overlap >= 0
        self.size, self.overlap = size, overlap

    def split(self, doc: Document) -> List[Chunk]:
        t = doc.content
        step = self.size - self.overlap
        pieces = [t[i:i + self.size] for i in range(0, len(t), step)]
        return _mk_chunks(doc, pieces, "fixed")


class RecursiveChunker:
    """Split on a hierarchy of separators, packing up to max_size."""
    def __init__(self, max_size: int = 500,
                 separators: Sequence[str] = ("\n\n", "\n", ". ", " ")) -> None:
        self.max_size = max_size
        self.separators = list(separators)

    def _split(self, text: str, seps: List[str]) -> List[str]:
        if len(text) <= self.max_size or not seps:
            return [text]
        sep = seps[0]
        parts = text.split(sep) if sep else list(text)
        out, buf = [], ""
        for part in parts:
            candidate = (buf + sep + part) if buf else part
            if len(candidate) <= self.max_size:
                buf = candidate
            else:
                if buf:
                    out.append(buf)
                if len(part) > self.max_size:
                    out.extend(self._split(part, seps[1:]))
                    buf = ""
                else:
                    buf = part
        if buf:
            out.append(buf)
        return out

    def split(self, doc: Document) -> List[Chunk]:
        return _mk_chunks(doc, self._split(doc.content, self.separators), "recursive")


class TokenAwareChunker:
    """Chunk by token count using tiktoken (heuristic fallback offline)."""
    def __init__(self, max_tokens: int = 128, overlap_tokens: int = 16,
                 model: str = "gpt-3.5-turbo") -> None:
        self.max_tokens, self.overlap_tokens, self.model = max_tokens, overlap_tokens, model

    def _encode(self, text: str):
        try:
            import tiktoken
            try:
                enc = tiktoken.encoding_for_model(self.model)
            except Exception:
                enc = tiktoken.get_encoding("cl100k_base")
            return enc, enc.encode(text)
        except Exception:
            return None, text.split()

    def split(self, doc: Document) -> List[Chunk]:
        enc, tokens = self._encode(doc.content)
        step = self.max_tokens - self.overlap_tokens
        pieces = []
        for i in range(0, len(tokens), step):
            window = tokens[i:i + self.max_tokens]
            pieces.append(enc.decode(window) if enc else " ".join(window))
        return _mk_chunks(doc, pieces, "token")


class SemanticChunker:
    """Group consecutive sentences while embedding similarity stays high."""
    def __init__(self, embed_fn: Callable[[str], Sequence[float]],
                 threshold: float = 0.6, max_chars: int = 800) -> None:
        self.embed_fn, self.threshold, self.max_chars = embed_fn, threshold, max_chars

    @staticmethod
    def _cos(a: Sequence[float], b: Sequence[float]) -> float:
        import math
        dot = sum(x*y for x, y in zip(a, b))
        na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(y*y for y in b))
        return dot/(na*nb) if na and nb else 0.0

    def split(self, doc: Document) -> List[Chunk]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", doc.content) if s.strip()]
        if not sentences:
            return []
        groups, cur = [], sentences[0]
        prev_emb = self.embed_fn(sentences[0])
        for s in sentences[1:]:
            emb = self.embed_fn(s)
            if self._cos(prev_emb, emb) >= self.threshold and len(cur) + len(s) <= self.max_chars:
                cur = cur + " " + s
            else:
                groups.append(cur); cur = s
            prev_emb = emb
        groups.append(cur)
        return _mk_chunks(doc, groups, "semantic")
