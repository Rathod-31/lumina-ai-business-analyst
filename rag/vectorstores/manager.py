"""Vector store manager with failover + auto-recovery (Phase 3.5).

Topology:
  - PRIMARY   : Qdrant
  - MIRROR    : ChromaDB (writes mirrored asynchronously/best-effort)
  - EMERGENCY : FAISS / in-memory (always available)

Reads/writes prefer the primary. If the primary is down, the manager fails over
(primary -> mirror -> emergency) and remembers it is degraded. On the next call
it probes the primary; when the primary returns healthy, it auto-recovers.

Backends are injected VectorStoreBase instances so this is fully testable with
in-memory stores standing in for Qdrant/Chroma/FAISS.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from rag.vectorstores.base import SearchResult, VectorRecord, VectorStoreBase


class VectorStoreManager:
    def __init__(self, primary: VectorStoreBase, mirror: Optional[VectorStoreBase] = None,
                 emergency: Optional[VectorStoreBase] = None) -> None:
        self.primary = primary
        self.mirror = mirror
        self.emergency = emergency
        self.degraded = False
        self.events: List[str] = []

    # -- helpers --------------------------------------------------------------
    def _chain(self) -> List[VectorStoreBase]:
        chain = [self.primary]
        if self.mirror is not None:
            chain.append(self.mirror)
        if self.emergency is not None:
            chain.append(self.emergency)
        return chain

    def _maybe_recover(self) -> None:
        if self.degraded and self.primary.health():
            self.degraded = False
            self.events.append("primary_recovered")

    # -- writes ---------------------------------------------------------------
    def upsert(self, records: List[VectorRecord]) -> None:
        """Write to primary, and best-effort mirror + emergency.

        The emergency store is kept in sync on every write so it can actually
        serve reads when both primary and mirror are down.
        """
        self._maybe_recover()
        try:
            self.primary.upsert(records)
        except Exception:
            self.degraded = True
            self.events.append("primary_write_failed")
        if self.mirror is not None:
            try:
                self.mirror.upsert(records)
            except Exception:
                self.events.append("mirror_write_failed")
        if self.emergency is not None:
            try:
                self.emergency.upsert(records)
            except Exception:
                self.events.append("emergency_write_failed")

    # -- reads ----------------------------------------------------------------
    def search(self, vector: Sequence[float], top_k: int = 5,
               filters: Dict[str, Any] | None = None) -> List[SearchResult]:
        self._maybe_recover()
        last_err: Optional[Exception] = None
        for store in self._chain():
            try:
                results = store.search(vector, top_k=top_k, filters=filters)
                if store is not self.primary:
                    self.degraded = True
                    self.events.append(f"served_from_{getattr(store,'name','fallback')}")
                return results
            except Exception as e:  # noqa: BLE001
                last_err = e
                if store is self.primary:
                    self.degraded = True
                    self.events.append("primary_read_failed")
                continue
        raise RuntimeError(f"All vector stores failed: {last_err}")

    def health(self) -> Dict[str, bool]:
        return {
            "primary": self.primary.health(),
            "mirror": self.mirror.health() if self.mirror is not None else False,
            "emergency": self.emergency.health() if self.emergency is not None else False,
            "degraded": self.degraded,
        }
