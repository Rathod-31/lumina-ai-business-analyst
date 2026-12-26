"""Check sales intent against independent aggregations of seeded rows."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import pytest

from database.sales_query import compile_sales, Unsupported
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client
from tests.integration.test_sales_accuracy import facts


def totals(rows, *keys):
    groups = defaultdict(Decimal)
    for row in rows:
        groups[tuple(row[k] for k in keys)] += Decimal(str(row["revenue"]))
    return {k: float(v) for k, v in groups.items()}


@pytest.mark.parametrize("phrase,key", [
    ("customer segment", "segment"), ("product category", "category"),
    ("customer segments", "segment"), ("product categories", "category"),
])
def test_dimension_phrases(client, facts, phrase, key):
    rows = ask(client, "Show revenue by " + phrase)["results"]
    expected = totals(facts, key)
    assert len(rows) == len(expected)
    assert {(r[key],): r["total_revenue"] for r in rows} == expected


@pytest.mark.parametrize("phrase", ["mid market", "mid-market"])
def test_segment_filter(client, facts, phrase):
    rows = ask(client, f"Show total revenue for {phrase} customers")["results"]
    assert rows == [{"total_revenue": totals(facts, "segment")[("Mid-Market",)]}]


@pytest.mark.parametrize("question,scope", [
    ("Show total revenue in January last year", "jan"),
    ("Show total revenue in Q1 this year", "quarter"),
    ("Pichle mahine ka total revenue kitna tha?", "previous"),
])
def test_filtered_total(client, facts, question, scope):
    today = date.today()
    previous = today.replace(day=1) - timedelta(days=1)
    selected = [r for r in facts if {
        "jan": r["month"] == f"{today.year-1}-01",
        "quarter": r["quarter"] == f"{today.year}-Q1",
        "previous": r["month"] == previous.strftime("%Y-%m"),
    }[scope]]
    expected = [{"total_revenue": totals(selected)[()]}] if selected else []
    assert ask(client, question)["results"] == expected


def test_two_months(client, facts):
    today = date.today()
    prev = today.replace(day=1) - timedelta(days=1)
    months = {v.strftime("%Y-%m") for v in (today, prev)}
    expected = totals([r for r in facts if r["month"] in months], "month")
    rows = ask(client, "Show total revenue this month and last month")["results"]
    assert {(r["month"],): r["total_revenue"] for r in rows} == expected


@pytest.mark.parametrize("q", [
    "Show units sold and revenue by region", "Show revenue and units sold by region",
    "Show total revenue for 2025-01-01 and 2025-01-31",
    "Show revenue today and yesterday", "Show revenue in Q1 and Q2 last year",
])
def test_clarify_instead_of_partial_result(client, q):
    reply = ask(client, q)
    assert reply["route"] == "clarify" and not reply["results"] and not reply["sql"]
    if "2025-01" in q:
        assert "inclusive range" in reply["analysis"]
    if "units" in q:
        assert "single metric" in reply["analysis"]


def test_second_region(client, facts):
    ranked = sorted(totals(facts, "region").items(), key=lambda kv: (-kv[1], kv[0]))
    (name,), value = ranked[1]
    rows = ask(client, "Show the second highest region by revenue")["results"]
    assert rows == [{"region": name, "total_revenue": value}]


@pytest.mark.parametrize("rank,n,sign", [("top", 3, -1), ("bottom", 2, 1)])
def test_per_region(client, facts, rank, n, sign):
    grouped = defaultdict(list)
    for (region, product), amount in totals(facts, "region", "product").items():
        grouped[region].append((product, amount))
    expected = [(region, name, value) for region in sorted(grouped)
                for name, value in sorted(grouped[region], key=lambda x: (sign*x[1], x[0]))[:n]]
    rows = ask(client, f"Show the {rank} {n} products per region by revenue")["results"]
    assert [(r["region"], r["product"], r["total_revenue"]) for r in rows] == expected


def test_explicit_ranges_and_year_boundary():
    day = date(2026, 1, 7)
    assert compile_sales("Revenue last month and this month", day).scope == "2025-12-01 to 2026-01-07"
    assert compile_sales("Revenue in February last year", date(2025, 1, 5)).scope == "2024-02-01 to 2024-02-29"
    for span in ("between 2024-02-28 and 2024-02-29", "from 2024-02-28 to 2024-02-29"):
        assert compile_sales("Revenue " + span, day).scope == "2024-02-28 to 2024-02-29"


@pytest.mark.parametrize("q", ["Revenue in Q5 this year", "Third highest region by sales",
                               "Top 2 regions per product by revenue", "Top 0 products per region"])
def test_unsupported_ranking_and_dates(q):
    with pytest.raises(Unsupported):
        compile_sales(q)
