"""Guardrails: citations + context-window management + grounding (Phase 3.11)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from llm.token_budget import count_tokens
from rag.types import RetrievedChunk


@dataclass
class GroundedContext:
    context: str
    citations: List[dict] = field(default_factory=list)
    used_chunks: List[RetrievedChunk] = field(default_factory=list)
    dropped: int = 0


class Guardrails:
    def __init__(self, max_context_tokens: int = 2000, min_score: float = 0.0) -> None:
        self.max_context_tokens = max_context_tokens
        self.min_score = min_score

    def build_context(self, chunks: List[RetrievedChunk]) -> GroundedContext:
        """Filter low-score chunks, pack within the token budget, number citations."""
        kept: List[RetrievedChunk] = []
        parts: List[str] = []
        citations: List[dict] = []
        used = 0
        dropped = 0
        for ch in chunks:
            if ch.score < self.min_score:
                dropped += 1
                continue
            block = f"[{len(kept)+1}] {ch.text}"
            t = count_tokens(block)
            if used + t > self.max_context_tokens:
                dropped += 1
                continue
            kept.append(ch); parts.append(block); used += t
            citations.append({"n": len(kept), "source": ch.source, "chunk_id": ch.chunk_id,
                              "score": round(ch.score, 4)})
        return GroundedContext(context="\n\n".join(parts), citations=citations,
                               used_chunks=kept, dropped=dropped)

    def is_grounded(self, chunks: List[RetrievedChunk]) -> bool:
        """True if there is at least one sufficiently relevant chunk to answer from."""
        return any(c.score >= self.min_score for c in chunks) and len(chunks) > 0

    def refusal_message(self) -> str:
        return ("I don't have enough grounded information in the provided documents "
                "to answer that. Try rephrasing or adding a relevant source.")
