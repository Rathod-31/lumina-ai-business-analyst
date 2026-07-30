"""Neo4j graph RAG — interface stub (Phase 3.16, [stub]).

Interface-ready so the pipeline can call graph retrieval later; the concrete
Neo4j implementation is intentionally deferred to avoid scope bloat. Enable by
implementing `_driver()` and the query methods against a running Neo4j.
"""
from __future__ import annotations

from typing import Any, Dict, List


class Neo4jGraphRAG:
    def __init__(self, uri: str = "bolt://localhost:7687",
                 user: str = "neo4j", password: str = "neo4j") -> None:
        self.uri, self.user, self.password = uri, user, password
        self.enabled = False  # flip to True once implemented

    def add_entities(self, triples: List[tuple]) -> None:
        raise NotImplementedError("Neo4j graph RAG is a stub (Phase 3.16).")

    def graph_search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        raise NotImplementedError("Neo4j graph RAG is a stub (Phase 3.16).")

    def health(self) -> bool:
        return self.enabled
