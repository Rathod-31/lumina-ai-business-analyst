"""Schema registry (Phase 4.4/4.5): auto-discovery, caching, similarity search.

Discovers tables/columns via a connector, caches the result (injectable cache;
defaults to in-process dict, Redis in prod), and finds the tables most relevant
to a natural-language question via an injectable embedding function.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

EmbedFn = Callable[[str], Sequence[float]]


def _cos(a, b):
    dot = sum(x*y for x, y in zip(a, b))
    na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(y*y for y in b))
    return dot/(na*nb) if na and nb else 0.0


@dataclass
class SchemaRegistry:
    connector: Any
    embed_fn: Optional[EmbedFn] = None
    cache: Dict[str, Any] = field(default_factory=dict)
    _table_embeddings: Dict[str, Sequence[float]] = field(default_factory=dict)

    def discover(self, refresh: bool = False) -> Dict[str, Any]:
        if not refresh and "schema" in self.cache:
            return self.cache["schema"]
        schema = {}
        for t in self.connector.list_tables():
            schema[t] = self.connector.get_schema(t)
        self.cache["schema"] = schema
        if self.embed_fn:
            for t, meta in schema.items():
                text = t + " " + " ".join(c["name"] for c in meta["columns"])
                self._table_embeddings[t] = self.embed_fn(text)
        return schema

    def table_names(self) -> List[str]:
        return list(self.discover().keys())

    def relevant_tables(self, question: str, top_k: int = 3) -> List[str]:
        self.discover()
        if not self.embed_fn or not self._table_embeddings:
            # fallback: lexical overlap
            q = set(question.lower().split())
            scored = [(t, len(q & set(t.lower().split("_")))) for t in self.table_names()]
            scored.sort(key=lambda x: x[1], reverse=True)
            return [t for t, _ in scored[:top_k]]
        qv = self.embed_fn(question)
        scored = [(t, _cos(qv, v)) for t, v in self._table_embeddings.items()]
        scored.sort(key=lambda x: x[1], reverse=True)
        return [t for t, _ in scored[:top_k]]

    def schema_prompt(self, tables: Optional[List[str]] = None) -> str:
        schema = self.discover()
        tables = tables or list(schema)
        lines = []
        for t in tables:
            cols = ", ".join(f"{c['name']} {c['type']}" for c in schema[t]["columns"])
            lines.append(f"{t}({cols})")
        return "\n".join(lines)
