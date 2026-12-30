"""
api/routes/graph.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 5 — Knowledge Graph routes.

Endpoints:
  POST /api/graph/build       → Seed graph from DB entities + relationships
  POST /api/graph/query       → Neighbors / path queries on the graph
  GET  /api/graph/visualize   → Full graph as node/edge list + Chart.js config

Backend: KnowledgeGraph with InMemoryGraph fallback (Neo4j optional).
State:   Module-level singleton — graph persists across requests until
         server restart or a new /build call resets it.

Auth: Bearer token (Header-based, same pattern as all previous routes)
Data: Reads from sample_data/business.sqlite3 for /build.

Schema (verified):
  customers : id, name, segment, region_id
  companies : id, name, industry, founded_year
  regions   : id, name, country
  products  : id, name, category, unit_price
  sales     : id, sale_date, company_id, region_id, product_id,
              customer_id, quantity, unit_price, revenue
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Knowledge Graph"])

# ─────────────────────────────────────────────────────────────────────────────
# Database path
# ─────────────────────────────────────────────────────────────────────────────
from config.settings import settings as _runtime_settings
_DB_PATH = _runtime_settings.business_path

# ─────────────────────────────────────────────────────────────────────────────
# Module-level graph singleton
# ─────────────────────────────────────────────────────────────────────────────
_GRAPH: Optional[Any] = None
_GRAPH_STATS: Dict[str, Any] = {}
_GRAPH_SEEDED = False


def _get_graph() -> Any:
    if _GRAPH is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Knowledge graph not yet built. "
                "Call POST /api/graph/build first."
            ),
        )
    return _GRAPH


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency
# ─────────────────────────────────────────────────────────────────────────────
def _require_auth(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1]
    username = decode_token(token)
    if not username:
        raise HTTPException(
            status_code=401,
            detail="invalid or expired token",
        )
    return username


# ─────────────────────────────────────────────────────────────────────────────
# DB helpers
# ─────────────────────────────────────────────────────────────────────────────
def _check_db() -> None:
    if not _DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Database not found at {_DB_PATH}",
        )


def _load_triples() -> Tuple[List[Tuple[str, str, str]], Dict[str, int]]:
    """
    Build triples from the verified sales database schema.

    Triples generated:
      Customer:<name>  PURCHASED    Product:<name>
      Product:<name>   BELONGS_TO   Category:<category>
      Customer:<name>  IN_SEGMENT   Segment:<segment>
      Customer:<name>  LOCATED_IN   Region:<name>      (customers.region_id)
      Company:<name>   OPERATES_IN  Region:<name>      (via sales)
      Company:<name>   IN_INDUSTRY  Industry:<industry>
      Product:<name>   SOLD_IN      Region:<name>      (via sales)
    """
    _check_db()
    triples: List[Tuple[str, str, str]] = []
    seen: set = set()

    def _add(s: str, r: str, o: str) -> None:
        key = (s, r, o)
        if key not in seen:
            seen.add(key)
            triples.append(key)

    with sqlite3.connect(str(_DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row

        # ── Customer → Product (PURCHASED) via sales ─────────────────────
        rows = conn.execute(
            """
            SELECT DISTINCT
                   c.name  AS customer_name,
                   p.name  AS product_name
            FROM   sales s
            JOIN   customers c ON c.id = s.customer_id
            JOIN   products  p ON p.id = s.product_id
            LIMIT  500
            """
        ).fetchall()
        for r in rows:
            _add(f"Customer:{r['customer_name']}",
                 "PURCHASED",
                 f"Product:{r['product_name']}")

        # ── Product → Category (BELONGS_TO) ──────────────────────────────
        rows = conn.execute(
            """
            SELECT DISTINCT name, category
            FROM   products
            WHERE  category IS NOT NULL
            """
        ).fetchall()
        for r in rows:
            _add(f"Product:{r['name']}",
                 "BELONGS_TO",
                 f"Category:{r['category']}")

        # ── Customer → Segment (IN_SEGMENT) ──────────────────────────────
        rows = conn.execute(
            """
            SELECT DISTINCT name, segment
            FROM   customers
            WHERE  segment IS NOT NULL
            """
        ).fetchall()
        for r in rows:
            _add(f"Customer:{r['name']}",
                 "IN_SEGMENT",
                 f"Segment:{r['segment']}")

        # ── Customer → Region (LOCATED_IN via customers.region_id) ───────
        rows = conn.execute(
            """
            SELECT DISTINCT c.name AS customer_name,
                            re.name AS region_name
            FROM   customers c
            JOIN   regions re ON re.id = c.region_id
            WHERE  re.name IS NOT NULL
            """
        ).fetchall()
        for r in rows:
            _add(f"Customer:{r['customer_name']}",
                 "LOCATED_IN",
                 f"Region:{r['region_name']}")

        # ── Company → Region (OPERATES_IN via sales) ──────────────────────
        rows = conn.execute(
            """
            SELECT DISTINCT co.name AS company_name,
                            re.name AS region_name
            FROM   sales s
            JOIN   companies co ON co.id = s.company_id
            JOIN   regions   re ON re.id = s.region_id
            """
        ).fetchall()
        for r in rows:
            _add(f"Company:{r['company_name']}",
                 "OPERATES_IN",
                 f"Region:{r['region_name']}")

        # ── Company → Industry (IN_INDUSTRY) ─────────────────────────────
        rows = conn.execute(
            """
            SELECT DISTINCT name, industry
            FROM   companies
            WHERE  industry IS NOT NULL
            """
        ).fetchall()
        for r in rows:
            _add(f"Company:{r['name']}",
                 "IN_INDUSTRY",
                 f"Industry:{r['industry']}")

        # ── Product → Region (SOLD_IN via sales) ─────────────────────────
        rows = conn.execute(
            """
            SELECT DISTINCT p.name  AS product_name,
                            re.name AS region_name
            FROM   sales s
            JOIN   products p  ON p.id  = s.product_id
            JOIN   regions  re ON re.id = s.region_id
            """
        ).fetchall()
        for r in rows:
            _add(f"Product:{r['product_name']}",
                 "SOLD_IN",
                 f"Region:{r['region_name']}")

    # ── Count unique nodes per type ───────────────────────────────────────
    all_nodes: set = set()
    for s, _, o in triples:
        all_nodes.add(s)
        all_nodes.add(o)

    def _count(prefix: str) -> int:
        return len({n for n in all_nodes if n.startswith(prefix)})

    counts = {
        "customers":     _count("Customer:"),
        "products":      _count("Product:"),
        "categories":    _count("Category:"),
        "segments":      _count("Segment:"),
        "regions":       _count("Region:"),
        "companies":     _count("Company:"),
        "industries":    _count("Industry:"),
        "total_nodes":   len(all_nodes),
        "total_triples": len(triples),
    }
    return triples, counts


# ─────────────────────────────────────────────────────────────────────────────
# Lumina colour map
# ─────────────────────────────────────────────────────────────────────────────
_NODE_COLORS: Dict[str, str] = {
    "Customer":  "#8AB4D6",   # Blue
    "Product":   "#E5B15C",   # Gold
    "Category":  "#6FB8B2",   # Teal
    "Segment":   "#7FB08A",   # Green
    "Company":   "#A099D9",   # Purple
    "Region":    "#E85A4F",   # Red
    "Industry":  "#F0F2E9",   # Paper
}

_RELATION_COLORS: Dict[str, str] = {
    "PURCHASED":   "#8AB4D6",
    "BELONGS_TO":  "#6FB8B2",
    "IN_SEGMENT":  "#7FB08A",
    "LOCATED_IN":  "#E5B15C",
    "OPERATES_IN": "#A099D9",
    "IN_INDUSTRY": "#F0F2E9",
    "SOLD_IN":     "#E85A4F",
}


def _node_type(name: str) -> str:
    return name.split(":")[0] if ":" in name else "Unknown"


def _node_color(name: str) -> str:
    return _NODE_COLORS.get(_node_type(name), "#A8B8C8")


# ─────────────────────────────────────────────────────────────────────────────
# Chart builder
# ─────────────────────────────────────────────────────────────────────────────
def _graph_chart(
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    total_triples: int,
) -> Dict[str, Any]:
    """
    Chart.js scatter — nodes colour-coded by entity type.
    Positions assigned by type column + index within type.
    """
    type_groups: Dict[str, List[str]] = {}
    for n in nodes:
        t = _node_type(n["id"])
        type_groups.setdefault(t, []).append(n["id"])

    positions: Dict[str, Tuple[float, float]] = {}
    for col, t in enumerate(type_groups.keys()):
        members = type_groups[t]
        for row, nid in enumerate(members):
            positions[nid] = (col * 2.0, row * 1.5)

    datasets: List[Dict[str, Any]] = []
    for t, members in type_groups.items():
        color = _NODE_COLORS.get(t, "#A8B8C8")
        datasets.append({
            "label": t,
            "data": [
                {
                    "x": positions[nid][0],
                    "y": positions[nid][1],
                    "label": nid.split(":", 1)[1] if ":" in nid else nid,
                }
                for nid in members
            ],
            "backgroundColor": color,
            "pointRadius": 8,
            "pointHoverRadius": 12,
        })

    return {
        "type": "scatter",
        "data": {"datasets": datasets},
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {
                    "labels": {
                        "color": "#A8B8C8",
                        "font": {"family": "Inter", "size": 12},
                    }
                },
                "title": {
                    "display": True,
                    "text": (
                        f"Knowledge Graph — {len(nodes)} nodes, "
                        f"{total_triples} triples"
                    ),
                    "color": "#A8B8C8",
                    "font": {"family": "Inter", "size": 14, "weight": "600"},
                },
                "tooltip": {
                    "backgroundColor": "#162C4A",
                    "titleColor": "#A8B8C8",
                    "bodyColor": "#F0F2E9",
                    "borderColor": "#8AB4D6",
                    "borderWidth": 1,
                },
            },
            "scales": {
                "x": {"display": False},
                "y": {"display": False},
            },
        },
        "metadata": {
            "node_count":    len(nodes),
            "edge_count":    len(edges),
            "triple_count":  total_triples,
            "node_types":    list(type_groups.keys()),
            "relation_types": list(_RELATION_COLORS.keys()),
            "color_map":     _NODE_COLORS,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class BuildRequest(BaseModel):
    reset: bool = Field(
        default=True,
        description="Clear the existing graph before seeding.",
    )
    extra_triples: Optional[List[List[str]]] = Field(
        default=None,
        description=(
            "Additional triples to add after DB seed. "
            "Each item must be [subject, relation, object]."
        ),
        examples=[[["Customer:Alice", "REFERRED_BY", "Customer:Bob"]]],
    )


class QueryRequest(BaseModel):
    query_type: str = Field(
        description="'neighbors' or 'path'.",
        examples=["neighbors"],
    )
    node: str = Field(
        description="Source node (e.g. 'Customer:Acme Corp').",
        examples=["Customer:Acme Corp"],
    )
    target: Optional[str] = Field(
        default=None,
        description="Target node for path queries.",
        examples=["Region:West"],
    )
    max_depth: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Maximum DFS depth for path queries.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class BuildResponse(BaseModel):
    backend: str
    reset: bool
    triples_loaded: int
    entity_counts: Dict[str, int]
    extra_triples_added: int
    sample_triples: List[List[str]]


class NeighborItem(BaseModel):
    relation: str
    target: str
    target_type: str
    target_color: str


class QueryResponse(BaseModel):
    query_type: str
    node: str
    result_count: int
    neighbors: Optional[List[NeighborItem]] = None
    path: Optional[List[str]] = None
    path_found: Optional[bool] = None


class GraphNode(BaseModel):
    id: str
    label: str
    node_type: str
    color: str


class GraphEdge(BaseModel):
    source: str
    relation: str
    target: str
    color: str


class VisualizeResponse(BaseModel):
    backend: str
    node_count: int
    edge_count: int
    triple_count: int
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    chart: Dict[str, Any]


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/build",
    response_model=BuildResponse,
    summary="Build Knowledge Graph",
    description=(
        "Seed the in-memory knowledge graph from the sales database.\n\n"
        "**Entities:** Customer, Product, Category, Segment, Region, "
        "Company, Industry.\n\n"
        "**Relations:** PURCHASED, BELONGS_TO, IN_SEGMENT, LOCATED_IN, "
        "OPERATES_IN, IN_INDUSTRY, SOLD_IN.\n\n"
        "Graph persists as a module-level singleton until server restart "
        "or reset=true."
    ),
)
def build_graph(
    body: BuildRequest,
    _user: str = Depends(_require_auth),
) -> BuildResponse:
    global _GRAPH, _GRAPH_STATS, _GRAPH_SEEDED

    try:
        from analytics.knowledge_graph import KnowledgeGraph
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"KnowledgeGraph module unavailable: {exc}",
        )

    if body.reset or _GRAPH is None:
        _GRAPH = KnowledgeGraph()

    try:
        triples, counts = _load_triples()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to load graph data from DB: {exc}",
        )

    for subj, rel, obj in triples:
        _GRAPH.add_triple(subj, rel, obj)

    extra_count = 0
    if body.extra_triples:
        for item in body.extra_triples:
            if len(item) != 3:
                raise HTTPException(
                    status_code=422,
                    detail=f"Each extra_triple must be [subject, relation, object]. Got: {item}",
                )
            _GRAPH.add_triple(str(item[0]), str(item[1]), str(item[2]))
            extra_count += 1

    _GRAPH_SEEDED = True
    _GRAPH_STATS = {
        "backend": _GRAPH.backend,
        "triples": len(triples) + extra_count,
        "counts": counts,
    }

    return BuildResponse(
        backend=_GRAPH.backend,
        reset=body.reset,
        triples_loaded=len(triples),
        entity_counts=counts,
        extra_triples_added=extra_count,
        sample_triples=[[s, r, o] for s, r, o in triples[:10]],
    )


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Query Knowledge Graph",
    description=(
        "**neighbors:** return all (relation, target) pairs reachable from node.\n\n"
        "**path:** DFS path between node and target (max_depth controls depth). "
        "Returns null path if unreachable.\n\n"
        "Call POST /api/graph/build first."
    ),
)
def query_graph(
    body: QueryRequest,
    _user: str = Depends(_require_auth),
) -> QueryResponse:
    graph = _get_graph()

    if body.query_type == "neighbors":
        try:
            raw: List[Tuple[str, str]] = graph.neighbors(body.node)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Neighbor query failed: {exc}")

        neighbors = [
            NeighborItem(
                relation=rel,
                target=tgt,
                target_type=_node_type(tgt),
                target_color=_node_color(tgt),
            )
            for rel, tgt in raw
        ]
        return QueryResponse(
            query_type="neighbors",
            node=body.node,
            result_count=len(neighbors),
            neighbors=neighbors,
        )

    elif body.query_type == "path":
        if body.target is None:
            raise HTTPException(
                status_code=422,
                detail="query_type='path' requires 'target' field.",
            )
        try:
            path_result: Optional[List[str]] = graph.path(
                start=body.node,
                goal=body.target,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Path query failed: {exc}")

        return QueryResponse(
            query_type="path",
            node=body.node,
            result_count=len(path_result) if path_result else 0,
            path=path_result,
            path_found=path_result is not None,
        )

    else:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown query_type '{body.query_type}'. Use 'neighbors' or 'path'.",
        )


@router.get(
    "/visualize",
    response_model=VisualizeResponse,
    summary="Visualize Knowledge Graph",
    description=(
        "Return the full graph as node + edge lists for Chart.js scatter, "
        "vis.js, or d3 force-directed rendering. "
        "Nodes are colour-coded by entity type using the Lumina design system.\n\n"
        "Call POST /api/graph/build first."
    ),
)
def visualize_graph(
    _user: str = Depends(_require_auth),
) -> VisualizeResponse:
    graph = _get_graph()

    try:
        raw_triples: List[Tuple[str, str, str]] = graph._mem.triples
    except AttributeError:
        raise HTTPException(
            status_code=500,
            detail="Cannot access graph internals — unexpected backend.",
        )

    node_ids: set = set()
    for s, _, o in raw_triples:
        node_ids.add(s)
        node_ids.add(o)

    nodes: List[GraphNode] = [
        GraphNode(
            id=nid,
            label=nid.split(":", 1)[1] if ":" in nid else nid,
            node_type=_node_type(nid),
            color=_node_color(nid),
        )
        for nid in sorted(node_ids)
    ]

    edges: List[GraphEdge] = [
        GraphEdge(
            source=s,
            relation=r,
            target=o,
            color=_RELATION_COLORS.get(r, "#A8B8C8"),
        )
        for s, r, o in raw_triples
    ]

    chart = _graph_chart(
        nodes=[{"id": n.id} for n in nodes],
        edges=[{"source": e.source, "target": e.target} for e in edges],
        total_triples=len(raw_triples),
    )

    return VisualizeResponse(
        backend=graph.backend,
        node_count=len(nodes),
        edge_count=len(edges),
        triple_count=len(raw_triples),
        nodes=nodes,
        edges=edges,
        chart=chart,
    )


