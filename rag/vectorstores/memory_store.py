"""In-memory vector store (the FAISS-equivalent emergency backend, Phase 3.5).

Pure-Python cosine search — always available, no external service. In production
the FAISS backend swaps in for speed; this implementation is the always-on
safety net and the fully-testable reference implementation.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence

from rag.vectorstores.base import SearchResult, VectorRecord, VectorStoreBase


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class InMemoryVectorStore(VectorStoreBase):
    def __init__(self, name: str = "memory") -> None:
        self.name = name
        self._data: Dict[str, VectorRecord] = {}
        self._up = True  # health toggle (for tests / simulated outages)

    def set_health(self, ok: bool) -> None:
        self._up = ok

    def upsert(self, records: List[VectorRecord]) -> None:
        if not self._up:
            raise ConnectionError(f"{self.name} store down")
        for r in records:
            self._data[r.id] = r

    def search(self, vector: Sequence[float], top_k: int = 5,
               filters: Dict[str, Any] | None = None) -> List[SearchResult]:
        if not self._up:
            raise ConnectionError(f"{self.name} store down")
        scored = []
        for r in self._data.values():
            if filters and not all(r.metadata.get(k) == v for k, v in filters.items()):
                continue
            scored.append(SearchResult(id=r.id, text=r.text,
                                       score=_cosine(vector, r.vector),
                                       metadata=r.metadata))
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]

    def save_to_disk(self, filepath: str) -> None:
        import json
        from pathlib import Path
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        dump_data = {}
        for rid, rec in self._data.items():
            dump_data[rid] = {
                "id": rec.id,
                "vector": list(rec.vector),
                "text": rec.text,
                "metadata": rec.metadata,
            }
        p.write_text(json.dumps(dump_data, indent=2))

    def load_from_disk(self, filepath: str) -> int:
        import json
        from pathlib import Path
        p = Path(filepath)
        if not p.exists():
            return 0
        try:
            dump_data = json.loads(p.read_text())
            for rid, d in dump_data.items():
                rec = VectorRecord(
                    id=d["id"],
                    vector=d["vector"],
                    text=d["text"],
                    metadata=d.get("metadata", {}),
                )
                self._data[rid] = rec
            return len(dump_data)
        except Exception as e:
            print(f"[vectorstore] load from disk failed: {e}")
            return 0

    def delete(self, ids: List[str]) -> None:
        for i in ids:
            self._data.pop(i, None)

    def health(self) -> bool:
        return self._up

    def __len__(self) -> int:
        return len(self._data)

