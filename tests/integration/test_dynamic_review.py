"""Check dynamic step selection against independent region and product totals."""
from collections import defaultdict
from decimal import Decimal

import pytest

from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, pdf, upload
from tests.integration.test_regional_review import reads, winner
from tests.integration.test_sales_accuracy import facts
from tools import turn


def sums(rows, key):
    amounts = defaultdict(Decimal)
    for row in rows:
        amounts[row[key]] += Decimal(str(row["revenue"]))
    return amounts


@pytest.mark.parametrize("direction,n", [("highest", 2), ("lowest", 3)])
def test_rank_to_products(client, facts, direction, n):
    regions = sums(facts, "region")
    area = (min if direction == "lowest" else max)(regions, key=regions.get)
    products = sums([r for r in facts if r["region"] == area], "product")
    reply = ask(client, f"Find the {direction} revenue region and show its top {n} products by revenue",
                parallel=True)
    assert reads(reply) == [turn.SALES, turn.SALES]
    assert reply["verification"] == "evidence_checked"
    assert reply["tool_plan"]["steps"] == ["rank_regions", "rank_products"]
    assert area in reply["analysis"]
    assert reply["results"] == [{"product": p, "total_revenue": float(products[p])}
                                for p in sorted(products, key=lambda p: (-products[p], p))[:n]]


def test_skip_year_comparison(client, facts):
    area = winner(facts)
    upload(client, "goals.pdf", pdf(f"{area} target INR 874000."))
    r = ask(client, "Show the top region by revenue and check its target in goals.pdf")
    assert reads(r) == [turn.SALES, turn.DOCS] and r["grounded"]
    assert "874000" in r["analysis"] and "Year-over-year" not in r["analysis"]
    assert r["results"][0]["region"] == area


def test_named_area_skips_rank(client):
    upload(client, "goals.pdf", pdf("South target INR 445500."))
    r = ask(client, "Compare South revenue with last year and check its target in goals.pdf")
    assert reads(r) == [turn.SALES, turn.DOCS]
    assert r["tool_plan"]["steps"] == ["compare_year_to_date", "lookup_region_target"]
    assert "445500" in r["analysis"] and "Year-over-year" in r["analysis"]
    assert "Highest" not in r["analysis"]


def test_all_steps(client, facts):
    area = winner(facts)
    upload(client, "targets.pdf", pdf(f"{area} target 882211"))
    r = ask(client, "Find the highest revenue region, compare it with last year, "
            "show its top 2 products by revenue and check its target from the uploaded PDF")
    assert reads(r) == [turn.SALES, turn.SALES, turn.SALES, turn.DOCS]
    assert "Year-over-year change" in r["analysis"] and "882211" in r["analysis"]
    assert len(r["results"]) == 2 and r["verification"] == "evidence_checked"


@pytest.mark.parametrize("question", [
    "Find the lowest revenue region in 2024 and show its top 2 products",
    "Find the highest revenue region and show its top 0 products",
    "Show the highest revenue region and show its top 15 products",
    "Find the top region by revenue and show its top 3 products by units",
    "Compare Mumbai revenue with last year and check its target in goals.pdf",
    "Show the top region by revenue and compare it with last year and compare it with last year",
])
def test_unresolved_plans_do_not_execute(client, question):
    reply = ask(client, question)
    assert reply["route"] == "clarify" and not reads(reply)


def test_failed_products_keep_only_verified_comparison(client, facts, monkeypatch):
    area = winner(facts)
    upload(client, "goals.pdf", pdf(f"{area} target INR 312555"))
    engine = client.app.state.orchestrator
    original = engine.source

    def changed(state, tool):
        result = original(state, tool)
        if "products" in state["question"]:
            result["results"][0]["total_revenue"] = 123456789
        return result

    monkeypatch.setattr(engine, "source", changed)
    reply = ask(client, "Find the top region by revenue, compare it with last year, "
                "show its top 2 products and check its target in goals.pdf")
    assert reads(reply) == [turn.SALES] * 3
    assert reply["verification"] == "partial" and "year" in reply["results"][0]
    assert not reply["citations"] and "123456789" not in str(reply)


def test_target_requested_first_runs_after_database(client, facts):
    area = winner(facts)
    upload(client, "targets.pdf", pdf(f"{area} target INR 554433"))
    r = ask(client, "Find the highest revenue region and check its target in targets.pdf "
            "then show its top 3 products")
    assert r["tool_plan"]["steps"] == ["rank_regions", "rank_products", "lookup_region_target"]
    assert reads(r) == [turn.SALES, turn.SALES, turn.DOCS]
    assert len(r["results"]) == 3 and "554433" in r["analysis"]


def test_polite_prefix_is_not_an_extra_step(client):
    r = ask(client, "Please show the top region by revenue and compare it with last year.")
    assert r["tool_plan"]["steps"] == ["rank_regions", "compare_year_to_date"]
    assert r["verification"] == "evidence_checked"
