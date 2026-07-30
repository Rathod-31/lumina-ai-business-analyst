"""Data lineage tracker.

Records a DAG of data operations (source -> transform -> output) so any result
can be traced back to its inputs. In-memory; export to JSON for audit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class LineageNode:
    node_id: str
    kind: str            # source | transform | output
    detail: str = ""
    inputs: List[str] = field(default_factory=list)


class LineageTracker:
    def __init__(self) -> None:
        self.nodes: Dict[str, LineageNode] = {}

    def add(self, node_id: str, kind: str, detail: str = "", inputs: List[str] | None = None) -> LineageNode:
        node = LineageNode(node_id, kind, detail, inputs or [])
        self.nodes[node_id] = node
        return node

    def ancestors(self, node_id: str) -> List[str]:
        seen, stack = [], list(self.nodes.get(node_id, LineageNode(node_id, "?")).inputs)
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.append(n)
            stack.extend(self.nodes.get(n, LineageNode(n, "?")).inputs)
        return seen

    def to_dict(self) -> Dict[str, dict]:
        return {nid: {"kind": n.kind, "detail": n.detail, "inputs": n.inputs}
                for nid, n in self.nodes.items()}
