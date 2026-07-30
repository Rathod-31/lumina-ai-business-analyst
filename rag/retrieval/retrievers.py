"""Retrieval strategies (Phase 3.6-3.10).

- SimilarityRetriever : embed query -> vector search
- MMRRetriever        : maximal marginal relevance (relevance + diversity)
- HybridRetriever     : BM25 (rank-bm25) fused with vector scores
- CrossEncoderReranker: re-score candidates with a cross-encoder (injectable)
- QueryExpander       : LLM/synonym query expansion (injectable llm_fn)
- HyDERetriever       : Hypothetical Document Embeddings (injectable llm_fn)
- ParentChildRetriever: search child chunks, return their parent documents
- metadata filtering  : passed straight through to the vector store

Everything takes injected embed_fn / store / llm_fn so it is testable offline.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Sequence

from rag.types import RetrievedChunk
from rag.vectorstores.base import SearchResult

EmbedFn = Callable[[str], Sequence[float]]
LLMFn = Callable[[str], str]


def _cos(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _to_chunks(results: List[SearchResult]) -> List[RetrievedChunk]:
    return [RetrievedChunk(text=r.text, source=r.metadata.get("source", ""),
                           chunk_id=r.id, score=r.score, metadata=r.metadata) for r in results]


class SimilarityRetriever:
    def __init__(self, store: Any, embed_fn: EmbedFn) -> None:
        self.store, self.embed_fn = store, embed_fn

    def retrieve(self, query: str, top_k: int = 5,
                 filters: Optional[Dict[str, Any]] = None) -> List[RetrievedChunk]:
        vec = self.embed_fn(query)
        return _to_chunks(self.store.search(vec, top_k=top_k, filters=filters))


class MMRRetriever:
    """Fetch a candidate pool, then greedily select for relevance + diversity."""
    def __init__(self, store: Any, embed_fn: EmbedFn, lambda_mult: float = 0.5) -> None:
        self.store, self.embed_fn, self.lam = store, embed_fn, lambda_mult

    def retrieve(self, query: str, top_k: int = 5, fetch_k: int = 20,
                 filters: Optional[Dict[str, Any]] = None) -> List[RetrievedChunk]:
        qv = self.embed_fn(query)
        pool = self.store.search(qv, top_k=fetch_k, filters=filters)
        if not pool:
            return []
        cand_vecs = {r.id: self.embed_fn(r.text) for r in pool}
        selected: List[SearchResult] = []
        remaining = list(pool)
        while remaining and len(selected) < top_k:
            best, best_score = None, -1e9
            for r in remaining:
                rel = _cos(qv, cand_vecs[r.id])
                div = max((_cos(cand_vecs[r.id], cand_vecs[s.id]) for s in selected), default=0.0)
                score = self.lam * rel - (1 - self.lam) * div
                if score > best_score:
                    best, best_score = r, score
            selected.append(best); remaining.remove(best)
        return _to_chunks(selected)


class HybridRetriever:
    """Fuse BM25 lexical scores with vector similarity (weighted sum)."""
    def __init__(self, store: Any, embed_fn: EmbedFn, corpus: List[Dict[str, Any]],
                 alpha: float = 0.5) -> None:
        self.store, self.embed_fn, self.alpha = store, embed_fn, alpha
        self.corpus = corpus  # [{"id","text","metadata"}]
        from rank_bm25 import BM25Okapi
        self._bm25 = BM25Okapi([c["text"].lower().split() for c in corpus])

    @staticmethod
    def _norm(xs: List[float]) -> List[float]:
        if not xs:
            return xs
        lo, hi = min(xs), max(xs)
        return [(x - lo) / (hi - lo) if hi > lo else 0.0 for x in xs]

    def retrieve(self, query: str, top_k: int = 5) -> List[RetrievedChunk]:
        # lexical
        bm = self._bm25.get_scores(query.lower().split())
        bm_n = self._norm(list(bm))
        # vector
        qv = self.embed_fn(query)
        vres = {r.id: r.score for r in self.store.search(qv, top_k=len(self.corpus))}
        vv = self._norm([vres.get(c["id"], 0.0) for c in self.corpus])
        fused = []
        for i, c in enumerate(self.corpus):
            score = self.alpha * vv[i] + (1 - self.alpha) * bm_n[i]
            fused.append(RetrievedChunk(text=c["text"], source=c.get("metadata", {}).get("source", ""),
                                        chunk_id=c["id"], score=score, metadata=c.get("metadata", {})))
        fused.sort(key=lambda x: x.score, reverse=True)
        return fused[:top_k]


class CrossEncoderReranker:
    """Re-rank candidates with a cross-encoder. scorer(query, text)->float injectable."""
    def __init__(self, scorer: Optional[Callable[[str, str], float]] = None,
                 model_id: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.model_id = model_id
        self._scorer = scorer
        self._model = None

    def _score(self, query: str, text: str) -> float:
        if self._scorer:
            return self._scorer(query, text)
        if self._model is None:
            from sentence_transformers import CrossEncoder  # lazy
            self._model = CrossEncoder(self.model_id)
        return float(self._model.predict([(query, text)])[0])

    def rerank(self, query: str, chunks: List[RetrievedChunk], top_k: int = 5) -> List[RetrievedChunk]:
        for c in chunks:
            c.score = self._score(query, c.text)
        chunks.sort(key=lambda x: x.score, reverse=True)
        return chunks[:top_k]


class QueryExpander:
    """Expand a query into variants (LLM-backed; simple fallback if no llm_fn)."""
    def __init__(self, llm_fn: Optional[LLMFn] = None) -> None:
        self.llm_fn = llm_fn

    def expand(self, query: str, n: int = 3) -> List[str]:
        variants = [query]
        if self.llm_fn:
            raw = self.llm_fn(f"Rewrite this query in {n} different ways, one per line: {query}")
            variants += [l.strip("-• ").strip() for l in raw.splitlines() if l.strip()]
        return list(dict.fromkeys(variants))[: n + 1]


class HyDERetriever:
    """Generate a hypothetical answer, embed it, and search with that vector."""
    def __init__(self, store: Any, embed_fn: EmbedFn, llm_fn: LLMFn) -> None:
        self.store, self.embed_fn, self.llm_fn = store, embed_fn, llm_fn

    def retrieve(self, query: str, top_k: int = 5) -> List[RetrievedChunk]:
        hypothetical = self.llm_fn(f"Write a short passage that answers: {query}")
        vec = self.embed_fn(hypothetical)
        return _to_chunks(self.store.search(vec, top_k=top_k))


class ParentChildRetriever:
    """Search child chunks; return their (deduplicated) parent documents."""
    def __init__(self, store: Any, embed_fn: EmbedFn, parent_lookup: Dict[str, Dict[str, Any]]) -> None:
        self.store, self.embed_fn, self.parents = store, embed_fn, parent_lookup

    def retrieve(self, query: str, top_k: int = 5, fetch_k: int = 20) -> List[RetrievedChunk]:
        vec = self.embed_fn(query)
        children = self.store.search(vec, top_k=fetch_k)
        seen, out = set(), []
        for ch in children:
            pid = ch.metadata.get("parent_id")
            if pid and pid not in seen and pid in self.parents:
                seen.add(pid)
                p = self.parents[pid]
                out.append(RetrievedChunk(text=p["text"], source=p.get("source", ""),
                                          chunk_id=pid, score=ch.score, metadata=p.get("metadata", {})))
            if len(out) >= top_k:
                break
        return out
