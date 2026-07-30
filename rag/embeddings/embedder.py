"""Multi-provider embedding manager for Enterprise RAG.

Primary: sentence-transformers (all-MiniLM-L6-v2)
Fallback 1: transformers library
Fallback 2: ChromaDB default
"""
from __future__ import annotations

from typing import List, Optional


class EmbeddingManager:
    """Multi-provider embedding manager with automatic fallback."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model_name = model_name
        self.model = None
        self.provider = None
        self.dimensions = 384
        self._initialize()

    def _initialize(self):
        """Try providers in order until one works."""
        # Provider 1: sentence-transformers
        try:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(self.model_name)
            self.provider = "sentence-transformers"
            self.dimensions = 384
            print(f"[embeddings] Initialized sentence-transformers ({self.model_name}, {self.dimensions} dims)")
            return
        except Exception as e:
            print(f"[embeddings] sentence-transformers unavailable ({e}), trying alternatives...")

        # Provider 2: HuggingFace transformers
        try:
            import torch
            from transformers import AutoModel, AutoTokenizer
            hugging_name = f"sentence-transformers/{self.model_name}"
            self._tokenizer = AutoTokenizer.from_pretrained(hugging_name)
            self._transformer = AutoModel.from_pretrained(hugging_name)
            self.provider = "transformers"
            self.dimensions = 384
            print(f"[embeddings] Initialized transformers library ({hugging_name}, 384 dims)")
            return
        except Exception as e:
            print(f"[embeddings] transformers library unavailable ({e})...")

        # Provider 3: ChromaDB default embedding function
        try:
            import chromadb.utils.embedding_functions as ef
            self._chroma_ef = ef.DefaultEmbeddingFunction()
            self.provider = "chromadb-default"
            self.dimensions = 384
            print("[embeddings] Initialized ChromaDB default embedding function")
            return
        except Exception as e:
            print(f"[embeddings] ChromaDB default embedding function unavailable ({e})...")

        raise RuntimeError(
            "NO EMBEDDING PROVIDER AVAILABLE!\n"
            "Please install sentence-transformers: pip install sentence-transformers"
        )

    def embed(self, text: str) -> List[float]:
        """Embed a single string into a float vector."""
        if not text:
            return [0.0] * self.dimensions

        if self.provider == "sentence-transformers":
            vec = self.model.encode(text)
            return vec.tolist() if hasattr(vec, "tolist") else list(vec)

        elif self.provider == "transformers":
            import torch
            inputs = self._tokenizer(
                text, return_tensors="pt", truncation=True, max_length=512, padding=True
            )
            with torch.no_grad():
                outputs = self._transformer(**inputs)
            embedding = outputs.last_hidden_state.mean(dim=1)
            return embedding[0].tolist()

        elif self.provider == "chromadb-default":
            vecs = self._chroma_ef([text])
            return vecs[0] if vecs else [0.0] * self.dimensions

        raise RuntimeError(f"Unknown embedding provider: {self.provider}")

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Batch embed multiple texts."""
        if not texts:
            return []

        if self.provider == "sentence-transformers":
            vecs = self.model.encode(texts)
            return vecs.tolist() if hasattr(vecs, "tolist") else [v.tolist() for v in vecs]

        elif self.provider == "chromadb-default":
            return self._chroma_ef(texts)

        return [self.embed(t) for t in texts]
