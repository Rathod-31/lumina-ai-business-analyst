"""ChromaDB Vector Store implementation for Enterprise RAG.

Provides persistent vector storage with cosine similarity search and metadata filtering.
Includes automatic fallback to InMemoryVectorStore.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


class ChromaVectorStore:
    """Persistent vector store using ChromaDB with cosine similarity."""

    def __init__(
        self,
        persist_dir: str = "storage/chromadb",
        collection_name: str = "lumina_documents",
    ):
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.client = None
        self.collection = None
        self._fallback_store = None
        self._initialize()

    def _initialize(self):
        try:
            import chromadb
            from chromadb.config import Settings

            Path(self.persist_dir).mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(
                path=self.persist_dir,
                settings=Settings(anonymized_telemetry=False),
            )
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            print(f"[vector_store] ChromaDB initialized at '{self.persist_dir}'. Count: {self.collection.count()}")
        except Exception as e:
            print(f"[vector_store] ChromaDB initialization failed: {e}. Using InMemoryVectorStore fallback.")
            from rag.vectorstores.memory_store import InMemoryVectorStore
            self._fallback_store = InMemoryVectorStore(name=self.collection_name)

    def add(self, chunks: List[Dict[str, Any]], embeddings: Optional[List[List[float]]] = None) -> int:
        """Add chunks and embeddings to the store."""
        if not chunks:
            return 0

        if self._fallback_store is not None:
            return self._fallback_store.add(chunks, embeddings)

        ids = []
        documents = []
        metadatas = []

        for i, chunk in enumerate(chunks):
            text = chunk.get("text", "")
            content_hash = hashlib.md5(text.encode("utf-8", errors="ignore")).hexdigest()[:12]
            chunk_id = f"chunk_{content_hash}_{i}"

            ids.append(chunk_id)
            documents.append(text)

            meta = {}
            raw_meta = chunk.get("metadata", {}) or {}
            for k, v in raw_meta.items():
                if isinstance(v, (str, int, float, bool)):
                    meta[k] = str(v) if isinstance(v, bool) else v
            metadatas.append(meta)

        kwargs: Dict[str, Any] = {
            "ids": ids,
            "documents": documents,
            "metadatas": metadatas,
        }
        if embeddings:
            kwargs["embeddings"] = embeddings

        try:
            self.collection.add(**kwargs)
            print(f"[vector_store] Added {len(ids)} chunks to ChromaDB. Total count: {self.collection.count()}")
            return len(ids)
        except Exception as e:
            print(f"[vector_store] ChromaDB add error: {e}")
            return 0

    def search(
        self,
        query_text: str,
        query_embedding: Optional[List[float]] = None,
        n_results: int = 10,
        where_filter: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Search for similar chunks."""
        if self._fallback_store is not None:
            return self._fallback_store.search(
                query_text=query_text,
                query_embedding=query_embedding,
                n_results=n_results,
                where_filter=where_filter,
            )

        count = self.count()
        if count == 0:
            return []

        limit = min(n_results, count)
        kwargs: Dict[str, Any] = {"n_results": limit}

        if query_embedding:
            kwargs["query_embeddings"] = [query_embedding]
        else:
            kwargs["query_texts"] = [query_text]

        if where_filter:
            kwargs["where"] = where_filter

        try:
            results = self.collection.query(**kwargs)
        except Exception as e:
            print(f"[vector_store] Search error: {e}")
            return []

        chunks = []
        if results and results.get("documents") and results["documents"]:
            docs = results["documents"][0]
            metas = results["metadatas"][0] if results.get("metadatas") else []
            dists = results["distances"][0] if results.get("distances") else []
            ids = results["ids"][0] if results.get("ids") else []

            for i, doc in enumerate(docs):
                dist = dists[i] if i < len(dists) else 0.5
                score = max(0.0, 1.0 - float(dist))

                meta = metas[i] if i < len(metas) else {}
                chunk_id = ids[i] if i < len(ids) else f"chunk_{i}"

                chunks.append({
                    "id": chunk_id,
                    "text": doc,
                    "metadata": meta,
                    "score": round(score, 4),
                })

        return chunks

    def count(self) -> int:
        if self._fallback_store is not None:
            return len(getattr(self._fallback_store, "_data", {}))
        try:
            return self.collection.count()
        except Exception:
            return 0

    def delete_by_source(self, source: str):
        """Delete all chunks from a specific source file."""
        if self._fallback_store is not None:
            return
        try:
            self.collection.delete(where={"source": source})
            print(f"[vector_store] Deleted chunks matching source='{source}'")
        except Exception as e:
            print(f"[vector_store] Delete error: {e}")
