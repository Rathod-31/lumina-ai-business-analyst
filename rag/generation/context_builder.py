"""Context Builder for Enterprise RAG.

Formats top-ranked chunks into structured context with metadata and citation objects.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class ContextBuilder:
    """Assemble retrieved chunks into structured context for LLM."""

    def build(self, chunks: List[Dict[str, Any]], max_tokens: int = 3000) -> str:
        """Build context string from ranked chunks.
        Each chunk labeled with source for explicit citation.
        """
        if not chunks:
            return ""

        context_parts = []
        total_chars = 0
        max_chars = max_tokens * 4  # approximate character budget for 3000 tokens

        for i, chunk in enumerate(chunks):
            meta = chunk.get("metadata", {}) or {}
            source = meta.get("source", f"Source {i+1}")
            section = meta.get("section", "")
            score = chunk.get("rerank_score", chunk.get("score", 0.0))

            header = f"[Source: {source}"
            if section:
                header += f" | Section: {section}"
            header += f" | Relevance: {score:.2f}]"

            chunk_text = f"{header}\n{chunk['text']}\n"

            if total_chars + len(chunk_text) > max_chars:
                break

            context_parts.append(chunk_text)
            total_chars += len(chunk_text)

        return "\n---\n".join(context_parts)

    def build_citations(self, chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Build citation objects for frontend and API responses."""
        citations = []
        for i, chunk in enumerate(chunks):
            meta = chunk.get("metadata", {}) or {}
            source = meta.get("source", "Unknown")
            score = chunk.get("rerank_score", chunk.get("score", 0.0))

            citations.append({
                "n": i + 1,
                "source": source,
                "filename": source,
                "score": round(float(score), 4),
                "chunk": chunk.get("text", "")[:300],
                "section": meta.get("section", ""),
            })

        return citations
