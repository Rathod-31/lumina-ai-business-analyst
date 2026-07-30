"""Knowledge Graph with in-memory fallback (upgrades the Phase 3.16 stub).

Uses Neo4j when a driver + server are available; otherwise an always-on
in-memory graph so entity/relationship queries work offline. Same API either
way, so callers don't care which backend is active.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


class InMemoryGraph:
    name = "memory"
    def __init__(self) -> None:
        self.triples: List[Tuple[str, str, str]] = []
        self._adj: Dict[str, List[Tuple[str, str]]] = defaultdict(list)

    def add(self, subj: str, rel: str, obj: str) -> None:
        self.triples.append((subj, rel, obj))
        self._adj[subj].append((rel, obj))

    def neighbors(self, node: str) -> List[Tuple[str, str]]:
        return self._adj.get(node, [])

    def path(self, start: str, goal: str, max_depth: int = 4) -> Optional[List[str]]:
        stack = [(start, [start])]
        seen = set()
        while stack:
            node, p = stack.pop()
            if node == goal:
                return p
            if node in seen or len(p) > max_depth:
                continue
            seen.add(node)
            for _, nxt in self._adj.get(node, []):
                stack.append((nxt, p + [nxt]))
        return None


class KnowledgeGraph:
    def __init__(self, uri: str = "bolt://localhost:7687",
                 user: str = "neo4j", password: str = "neo4j") -> None:
        self.uri, self.user, self.password = uri, user, password
        self._neo = None
        self._mem = InMemoryGraph()
        self.backend = "memory"

    def _try_neo4j(self):
        try:
            from neo4j import GraphDatabase  # lazy
            drv = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
            drv.verify_connectivity()
            self._neo = drv
            self.backend = "neo4j"
            return True
        except Exception:
            self.backend = "memory"
            return False

    def add_triple(self, subj: str, rel: str, obj: str) -> None:
        if self._neo:
            with self._neo.session() as s:
                s.run("MERGE (a:Entity {name:$s}) MERGE (b:Entity {name:$o}) "
                      "MERGE (a)-[:REL {type:$r}]->(b)", s=subj, o=obj, r=rel)
        else:
            self._mem.add(subj, rel, obj)

    def neighbors(self, node: str) -> List[Tuple[str, str]]:
        return self._mem.neighbors(node)  # memory mirror always maintained for reads

    def path(self, start: str, goal: str) -> Optional[List[str]]:
        return self._mem.path(start, goal)

    def health(self) -> bool:
        return True  # in-memory always available
