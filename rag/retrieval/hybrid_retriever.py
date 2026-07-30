"""Hybrid Retriever for Enterprise RAG.

Combines semantic vector search with keyword matching using Reciprocal Rank Fusion (RRF).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class HybridRetriever:
    """Combines semantic search + keyword search + metadata filtering.
    
    Uses Reciprocal Rank Fusion (RRF) to merge results.
    """

    def __init__(self, vector_store: Any, embedder: Any):
        self.store = vector_store
        self.embedder = embedder

    def retrieve(self, query_info: Dict[str, Any], top_k: int = 20) -> List[Dict[str, Any]]:
        """query_info: from QueryProcessor.process()
        Returns: list of {text, metadata, score, strategy}
        """
        results_semantic: List[Dict[str, Any]] = []
        results_keyword: List[Dict[str, Any]] = []

        where_filter = query_info.get("filters")

        # Strategy A: Semantic Search
        try:
            query_embedding = self.embedder.embed(query_info["expanded"])
            if query_embedding:
                results_semantic = self.store.search(
                    query_text=query_info["expanded"],
                    query_embedding=query_embedding,
                    n_results=top_k,
                    where_filter=where_filter,
                )
                for r in results_semantic:
                    r["strategy"] = "semantic"
        except Exception as e:
            print(f"[hybrid_retriever] Semantic search error: {e}")

        # Strategy B: Keyword Search (BM25-like matching across top keywords)
        keywords = query_info.get("keywords", [])
        for keyword in keywords[:5]:
            try:
                kw_results = self.store.search(
                    query_text=keyword,
                    n_results=5,
                    where_filter=where_filter,
                )
                for r in kw_results:
                    r["strategy"] = "keyword"
                results_keyword.extend(kw_results)
            except Exception as e:
                print(f"[hybrid_retriever] Keyword search error for '{keyword}': {e}")

        # Merge using Reciprocal Rank Fusion (RRF)
        merged = self._reciprocal_rank_fusion(results_semantic, results_keyword, k=60)

        # Deduplicate by content prefix
        seen = set()
        unique = []
        for item in merged:
            text_key = item["text"][:120].strip().lower()
            if text_key not in seen:
                seen.add(text_key)
                unique.append(item)

        return unique[:top_k]

    def _reciprocal_rank_fusion(self, *result_lists: List[Dict[str, Any]], k: int = 60) -> List[Dict[str, Any]]:
        """RRF merges multiple ranked lists.
        Score = sum(1 / (k + rank_i)) for each list.
        """
        scores: Dict[str, Dict[str, Any]] = {}

        for result_list in result_lists:
            for rank, item in enumerate(result_list):
                key = item["text"][:120].strip().lower()
                rrf_score = 1.0 / (k + rank + 1)

                if key in scores:
                    scores[key]["score"] += rrf_score
                else:
                    item_copy = dict(item)
                    item_copy["score"] = rrf_score + item.get("score", 0.0)
                    scores[key] = item_copy

        merged = sorted(scores.values(), key=lambda x: x["score"], reverse=True)
        return merged
