"""ReRanker module for Enterprise RAG.

Re-ranks candidate chunks using a CrossEncoder or retrieval confidence scoring.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional


class ReRanker:
    """Re-rank retrieved chunks using cross-encoder or LLM scoring.
    
    Takes top candidate chunks and returns the most relevant top_k chunks.
    """

    def __init__(self, llm_fn: Optional[Callable[[str], str]] = None):
        self.cross_encoder = None
        self.llm_fn = llm_fn
        self._initialize()

    def _initialize(self):
        """Try to load cross-encoder model."""
        try:
            from sentence_transformers import CrossEncoder
            self.cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
            print("[reranker] Loaded CrossEncoder model (cross-encoder/ms-marco-MiniLM-L-6-v2)")
        except Exception as e:
            print(f"[reranker] CrossEncoder model unavailable ({e}), using score-based re-ranking")

    def rerank(self, question: str, chunks: List[Dict[str, Any]], top_k: int = 5) -> List[Dict[str, Any]]:
        """Re-rank chunks by relevance to question.
        Returns top_k most relevant chunks.
        """
        if not chunks:
            return []

        if self.cross_encoder:
            return self._rerank_cross_encoder(question, chunks, top_k)
        else:
            return self._rerank_by_score(chunks, top_k)

    def _rerank_cross_encoder(self, question: str, chunks: List[Dict[str, Any]], top_k: int) -> List[Dict[str, Any]]:
        """Use cross-encoder for precise pairwise relevance scoring."""
        try:
            pairs = [(question, chunk["text"]) for chunk in chunks]
            scores = self.cross_encoder.predict(pairs)

            ranked_chunks = []
            for i, chunk in enumerate(chunks):
                c = dict(chunk)
                c["rerank_score"] = float(scores[i])
                ranked_chunks.append(c)

            ranked_chunks.sort(key=lambda x: x["rerank_score"], reverse=True)
            return ranked_chunks[:top_k]
        except Exception as e:
            print(f"[reranker] CrossEncoder inference error ({e}), falling back to retrieval score")
            return self._rerank_by_score(chunks, top_k)

    def _rerank_by_score(self, chunks: List[Dict[str, Any]], top_k: int) -> List[Dict[str, Any]]:
        """Fallback: sort by existing retrieval score."""
        ranked_chunks = [dict(c) for c in chunks]
        for c in ranked_chunks:
            c["rerank_score"] = c.get("score", 0.0)
        ranked_chunks.sort(key=lambda x: x["rerank_score"], reverse=True)
        return ranked_chunks[:top_k]
