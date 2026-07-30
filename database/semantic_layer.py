"""Semantic / metrics layer (Phase 4.10).

Maps business vocabulary (metrics, dimensions, synonyms) to SQL expressions so
natural-language questions resolve to correct SQL — the lever that lifts
text-to-SQL accuracy from ~40% to ~90%. Definitions are data, not code.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Metric:
    name: str
    expression: str          # SQL aggregate expression
    description: str = ""
    synonyms: List[str] = field(default_factory=list)


@dataclass
class Dimension:
    name: str
    expression: str
    synonyms: List[str] = field(default_factory=list)


class SemanticLayer:
    def __init__(self) -> None:
        self.metrics: Dict[str, Metric] = {}
        self.dimensions: Dict[str, Dimension] = {}
        self._syn: Dict[str, str] = {}

    def add_metric(self, m: Metric) -> None:
        self.metrics[m.name] = m
        for s in [m.name, *m.synonyms]:
            self._syn[s.lower()] = m.name

    def add_dimension(self, d: Dimension) -> None:
        self.dimensions[d.name] = d
        for s in [d.name, *d.synonyms]:
            self._syn[s.lower()] = d.name

    def resolve_metric(self, term: str) -> Optional[Metric]:
        key = self._syn.get(term.lower())
        return self.metrics.get(key) if key else None

    def resolve_dimension(self, term: str) -> Optional[Dimension]:
        key = self._syn.get(term.lower())
        return self.dimensions.get(key) if key else None

    def build_sql(self, metric_term: str, dimension_term: Optional[str] = None,
                  table: str = "sales") -> str:
        m = self.resolve_metric(metric_term)
        if not m:
            raise KeyError(f"Unknown metric: {metric_term}")
        if dimension_term:
            d = self.resolve_dimension(dimension_term)
            if not d:
                raise KeyError(f"Unknown dimension: {dimension_term}")
            return (f"SELECT {d.expression} AS {d.name}, {m.expression} AS {m.name} "
                    f"FROM {table} GROUP BY {d.expression} ORDER BY {m.name} DESC")
        return f"SELECT {m.expression} AS {m.name} FROM {table}"


def default_semantic_layer() -> SemanticLayer:
    """Metrics/dimensions for the sample sales schema."""
    sl = SemanticLayer()
    sl.add_metric(Metric("revenue", "SUM(revenue)", "Total revenue",
                         ["sales", "turnover", "total revenue", "income"]))
    sl.add_metric(Metric("avg_deal", "AVG(revenue)", "Average deal size",
                         ["average revenue", "average deal", "avg revenue"]))
    sl.add_metric(Metric("order_count", "COUNT(*)", "Number of orders",
                         ["orders", "deals", "transactions", "num sales"]))
    sl.add_metric(Metric("units", "SUM(quantity)", "Units sold",
                         ["quantity", "volume", "units sold"]))
    sl.add_dimension(Dimension("region", "region_id", ["by region", "regions", "geography"]))
    sl.add_dimension(Dimension("product", "product_id", ["by product", "products", "sku"]))
    sl.add_dimension(Dimension("customer", "customer_id", ["by customer", "customers", "client"]))
    return sl
