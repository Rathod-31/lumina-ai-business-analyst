"""Check the API against independent Python aggregation of the original tables."""
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

import pytest

from database.sales_query import compile_sales, period, Unsupported
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client


@pytest.fixture(scope="module")
def facts(seeded_db):
    with closing(sqlite3.connect(seeded_db.removeprefix("sqlite:///"))) as db:
        db.row_factory = sqlite3.Row
        lookup = {table: {r["id"]: dict(r) for r in db.execute(f"SELECT * FROM {table}")}
                  for table in ("customers", "products", "regions", "companies")}
        records = []
        for row in db.execute("SELECT * FROM sales"):
            r = dict(row)
            for key in ("customer", "region", "company", "product"):
                item = lookup[key + "s" if key != "company" else "companies"][r[key + "_id"]]
                r[key] = item["name"]
                if key == "product":
                    r["category"] = item["category"]
                if key == "customer":
                    r["segment"] = item["segment"]
            day = date.fromisoformat(r["sale_date"])
            r.update(day=day, month=r["sale_date"][:7], quarter=f"{day.year}-Q{(day.month-1)//3+1}")
            records.append(r)
    return records


def include(row, scope):
    now = date.today()
    last = now.replace(day=1) - timedelta(days=1)
    return {
        "all": True,
        "last": row["month"] == last.isoformat()[:7],
        "rolling": 0 <= (now-row["day"]).days < 30,
        "north": row["region"] == "North",
        "q3": row["day"].month in (7, 8, 9),
        "software": row["category"] == "Software",
    }[scope]


@pytest.mark.parametrize("q,dimensions,metric,scope", [
    ("Total units sold by region", ["region"], "total_units", "all"),
    ("Show order count by customer", ["customer"], "order_count", "all"),
    ("Average revenue by region", ["region"], "avg_revenue", "all"),
    ("Show total revenue last month", [], "total_revenue", "last"),
    ("Revenue by category and region", ["category", "region"], "total_revenue", "all"),
    ("Top 3 products by revenue", ["product"], "total_revenue", "all"),
    ("Bottom 4 products by sales", ["product"], "total_revenue", "all"),
    ("Revenue last 30 days", [], "total_revenue", "rolling"),
    ("Monthly revenue in North", ["month"], "total_revenue", "north"),
    ("Revenue by quarter", ["quarter"], "total_revenue", "all"),
    ("Order count by segment and region", ["segment", "region"], "order_count", "all"),
    ("Show sales by product and company", ["product", "company"], "total_revenue", "all"),
    ("Customer count by segment", ["segment"], "customer_count", "all"),
    ("Total units sold by product in Q3", ["product"], "total_units", "q3"),
    ("Software revenue by region", ["region"], "total_revenue", "software"),
    ("Sales by category and company and segment", ["category", "company", "segment"], "total_revenue", "all"),
])
def test_business_answers(client, facts, q, dimensions, metric, scope):
    result = ask(client, q)
    assert result["route"] == "sql_only", result["analysis"]
    groups = defaultdict(list)
    for row in facts:
        if include(row, scope):
            groups[tuple(row[k] for k in dimensions)].append(row)
    expected = {}
    for keys, rows in groups.items():
        total = sum(Decimal(str(r["revenue"])) for r in rows)
        expected[keys] = {
            "total_revenue": float(total),
            "avg_revenue": float((total / len(rows)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "total_units": sum(r["quantity"] for r in rows),
            "order_count": len(rows),
            "customer_count": len({r["customer_id"] for r in rows}),
        }[metric]
    if q.startswith(("Top", "Bottom")):
        n = int(q.split()[1])
        sign = -1 if q.startswith("Top") else 1
        expected = dict(sorted(expected.items(), key=lambda x: (sign*x[1], x[0]))[:n])
    actual = {tuple(r[k] for k in dimensions): r[metric] for r in result["results"]}
    assert actual == expected
    assert result["row_count"] == len(expected)
    if q.startswith(("Top", "Bottom")):
        assert list(actual) == list(expected)
    assert "forecast_next" not in result["statistics"]


@pytest.mark.parametrize("phrase, start, end", [
    ("last month", "2024-02-01", "2024-03-01"),
    ("last 30 days", "2024-02-15", "2024-03-16"),
    ("last quarter", "2023-10-01", "2024-01-01"),
    ("q4 2024", "2024-10-01", "2025-01-01"),
    ("last year", "2023-01-01", "2024-01-01"),
    ("2024-02-28 to 2024-02-29", "2024-02-28", "2024-03-01"),
])
def test_calendar(phrase, start, end):
    assert period(phrase, date(2024, 3, 15)) == (date.fromisoformat(start), date.fromisoformat(end))


@pytest.mark.parametrize("q", ["profit by region", "sales by city", "orders above 500",
                               "revenue 2025-02-30", "sales excluding North", "revenue in Q5"])
def test_no_silent_substitution(q):
    with pytest.raises(Unsupported):
        compile_sales(q)


def test_invalid_metric_rows():
    with pytest.raises(ValueError):
        compile_sales("order count").check([{"order_count": 1.5}])
    with pytest.raises(ValueError):
        compile_sales("total revenue").check([{"total_units": 42}])


def test_empty_period(client):
    result = ask(client, "Revenue in 1990")
    assert "No matching sales" in result["analysis"]
    assert result["charts"] == []


def test_no_simulated_forecast(client):
    result = ask(client, "Forecast sales next quarter")
    assert result["route"] == "analytics_focus"
    assert not result["predictions"] and not result["models_used"]
    assert "No predictive model" in result["analysis"]


@pytest.mark.parametrize("q", ["Sales in Mumbai", "Revenue for Atlantis", "Sales by country",
                               "Average monthly revenue", "Revenue and units by product"])
def test_ambiguous_scope(client, q):
    result = ask(client, q)
    assert result["route"] == "clarify" and not result["results"]


def test_orders_and_quantity_are_not_money(client):
    for q in ("How many sales?", "Quantity by region"):
        result = ask(client, q)
        assert result["results"] and "$" not in result["analysis"]


def test_explicit_year_and_region(client, facts):
    year = facts[0]["day"].year
    region = facts[0]["region"]
    q = f"Revenue in {region} in {year}"
    total = sum(r["revenue"] for r in facts if r["region"] == region and r["day"].year == year)
    assert ask(client, q)["results"][0]["total_revenue"] == pytest.approx(total, abs=.005)
