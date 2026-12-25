"""Compare the public API with independent calculations over the seed records."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import pytest

from database.sales_query import Unsupported, compile_sales
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client
from tests.integration.test_sales_accuracy import facts


def checked(client, question):
    result = ask(client, question)
    assert result["route"] == "sql_only" and result["verification"] == "evidence_checked"
    return result


def totals(facts, *keys):
    numbers = defaultdict(Decimal)
    for row in facts:
        numbers[tuple(row[k] for k in keys)] += Decimal(str(row["revenue"]))
    return {k: float(v) for k, v in numbers.items()}


@pytest.mark.parametrize("q,n", [
    ("Pichle 3 mahine ki sales dikhao.", 3),
    ("Pichhle 2 mahino ka revenue batao", 2),
    ("Show total revenue for the last 3 months", 3),
])
def test_completed_months(client, facts, q, n):
    end = date.today().replace(day=1)
    start = end
    for _ in range(n):
        start = (start - timedelta(days=1)).replace(day=1)
    selected = [r for r in facts if start <= r["day"] < end]
    result = checked(client, q)
    assert result["results"] == [{"total_revenue": totals(selected)[()]}]
    assert str(start) in result["analysis"] and str(end-timedelta(days=1)) in result["analysis"]


@pytest.mark.parametrize("q,idx", [("Kis region mein sabse zyada revenue aaya?", -1),
                                  ("Kaunse region me sabse kam sales hui?", 0)])
def test_extreme_region(client, facts, q, idx):
    value, name = sorted((v, k[0]) for k, v in totals(facts, "region").items())[idx]
    assert checked(client, q)["results"] == [{"region": name, "total_revenue": value}]


@pytest.mark.parametrize("q,key,n", [
    ("Har category ke top 3 products batao.", "category", 3),
    ("Top 2 products per category by revenue", "category", 2),
    ("Show top 2 products in every category by revenue", "category", 2),
    ("Har region ke top 2 products dikhao", "region", 2),
])
def test_ranked_products(client, facts, q, key, n):
    grouped = defaultdict(list)
    for (group, product), amount in totals(facts, key, "product").items():
        grouped[group].append((product, amount))
    expected = [{key: g, "product": p, "total_revenue": v} for g in sorted(grouped)
                for p, v in sorted(grouped[g], key=lambda pair: (-pair[1], pair[0]))[:n]]
    assert checked(client, q)["results"] == expected


@pytest.mark.parametrize("q", ["Iss month aur last month ki sales compare karo.",
                               "Pichle mahine aur is mahine ka revenue batao"])
def test_two_months(client, facts, q):
    today = date.today()
    previous = today.replace(day=1) - timedelta(days=1)
    months = {d.strftime("%Y-%m") for d in (today, previous)}
    expected = totals([r for r in facts if r["month"] in months], "month")
    rows = checked(client, q)["results"]
    assert rows == [{"month": k[0], "total_revenue": v} for k,v in sorted(expected.items())]


@pytest.mark.parametrize("q", ["Revenue aur quantity dono region-wise dikhao.",
                               "Quantity aur revenue dono har region ka batao",
                               "Show both revenue and units by region"])
def test_two_metrics(client, facts, q):
    result = checked(client, q)
    sums = totals(facts, "region")
    assert len(result["results"]) == len(sums)
    for row in result["results"]:
        assert row["total_revenue"] == sums[(row["region"],)]
        assert row["total_units"] == sum(r["quantity"] for r in facts if r["region"] == row["region"])
        assert f'{row["total_units"]:,}' in result["analysis"]


@pytest.mark.parametrize("q", ["Pichle 0 mahine ki sales", "Pichle 3 mahine aur last month ka revenue",
                               "Agle mahine ki sales", "Revenue aur profit dono dikhao",
                               "Har category ke top 0 products", "Pichle kuch mahino ki sales"])
def test_no_unfiltered_fallback(q):
    with pytest.raises(Unsupported):
        compile_sales(q)


def test_january_boundary():
    plan = compile_sales("Pichle 3 mahine ki sales", date(2026, 1, 15))
    assert plan.scope == "2025-10-01 to 2025-12-31"


@pytest.mark.parametrize("q,before,after", [
    ("Har category ke top 3 products batao", "PARTITION BY category", "PARTITION BY product"),
    ("Revenue aur quantity dono region-wise dikhao", "SUM(s.quantity)", "COUNT(s.quantity)"),
    ("Pichle 3 mahine ki sales dikhao", "s.sale_date >=", "s.sale_date >"),
])
def test_incorrect_sql_is_rejected(client, monkeypatch, q, before, after):
    from dataclasses import replace
    from database import sales_query
    plan = compile_sales(q)
    assert before in plan.sql
    monkeypatch.setattr(sales_query, "compile_sales", lambda _: replace(plan, sql=plan.sql.replace(before, after)))
    result = ask(client, q)
    assert result["verification"] == "failed" and not result["results"]


def test_monthly_units_difference(client):
    reply = checked(client, "Iss month aur last month ki quantity compare karo")
    rows = reply["results"]
    if len(rows) == 2:
        change = rows[1]["total_units"] - rows[0]["total_units"]
        assert f"{change:+,}" in reply["analysis"]


@pytest.mark.parametrize("question,regions", [
    ("Show revenue for North or West separately", {"North", "West"}),
    ("Show revenue by region without North", {"East", "West", "Central", "South"}),
    ("North ke alawa sabhi regions ki sales dikhao", {"East", "West", "Central", "South"}),
    ("West aur South ki sales alag alag dikhao", {"West", "South"}),
    ("East ke alava har region ka revenue batao", {"North", "West", "Central", "South"}),
    ("Revenue by region without Central in 2025", {"North", "West", "East", "South"}),
])
def test_region_scope(client, facts, question, regions):
    selected = [r for r in facts if r["region"] in regions and
                ("2025" not in question or r["day"].year == 2025)]
    reply = checked(client, question)
    expected = totals(selected, "region")
    assert len(reply["results"]) == len(expected) == len(regions)
    assert {(r["region"],): r["total_revenue"] for r in reply["results"]} == expected


@pytest.mark.parametrize("question", [
    "Sirf Mumbai ki sales batao", "Pune mein revenue dikhao", "Revenue without Mumbai",
    "North aur Pune ki sales", "Revenue by region without West and South",
    "Sales in North and Mumbai separately", "Sales without Hardware",
    "Revenue for North, South and Pune separately",
])
def test_unresolved_scope(client, question):
    result = ask(client, question)
    assert result["route"] == "clarify" and not result["results"] and not result["sql"]
    assert "region" in result["analysis"].lower()


def test_combined_regions_stay_combined(client, facts):
    chosen = [r for r in facts if r["region"] in {"West", "East"}]
    reply = checked(client, "Show total revenue for West and East combined")
    assert reply["results"] == [{"total_revenue": totals(chosen)[()]}]
