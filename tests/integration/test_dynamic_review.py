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
    "Find the lowest revenue region in fiscal 2024 and show its top 2 products",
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


@pytest.mark.parametrize("direction,size,hindi", [
    ("highest", 1, False), ("lowest", 2, False),
    ("highest", 2, True), ("lowest", 1, True),
])
def test_exclude_leaders_before_product_ranking(client, facts, direction, size, hindi):
    totals = sums(facts, "region")
    ordered = sorted(totals, key=totals.get, reverse=direction == "highest")
    omitted, area = ordered[:size], ordered[size]
    if hindi:
        word = "zyada" if direction == "highest" else "kam"
        q = (" aur ".join(omitted) + f" ko hata kar sabse {word} revenue wala region "
             "aur uske top 2 products dikhao")
    else:
        q = (f"Find the {direction} revenue region without " + " and ".join(omitted)
             + " and show its top 2 products")
    reply = ask(client, q, parallel=True)
    assert reads(reply) == [turn.SALES] * 2
    assert reply["verification"] == "evidence_checked"
    assert "excluding " + " and ".join(omitted) in reply["analysis"]
    assert f"{area} ({totals[area]:,.2f})" in reply["analysis"]
    amounts = sums([r for r in facts if r["region"] == area], "product")
    assert reply["results"] == [{"product": p, "total_revenue": float(amounts[p])}
                                for p in sorted(amounts, key=lambda p: (-amounts[p], p))[:2]]


@pytest.mark.parametrize("scope", ["East or West", "West and West", "West and Pune",
                                   "East and West and South", "East in Q9 2024"])
def test_invalid_exclusion_plan(client, scope):
    reply = ask(client, f"Find the top region by revenue without {scope} and show its top 2 products")
    assert reply["route"] == "clarify" and not reads(reply)


def test_filtered_region_to_pdf(client, facts):
    first = winner(facts)
    second = winner([r for r in facts if r["region"] != first])
    upload(client, "goals.pdf", pdf(f"{second} revenue target INR 458990"))
    r = ask(client, f"Find the top region by revenue excluding {first} and check its target in goals.pdf")
    assert reads(r) == [turn.SALES, turn.DOCS]
    assert r["verification"] == "evidence_checked" and "458990" in r["analysis"]
    assert r["results"][0]["region"] == second
    assert all(row["region"] != first for row in r["results"])


def test_failed_filtered_rank_stops_chain(client, monkeypatch):
    engine = client.app.state.orchestrator
    original = engine.source

    def changed(state, tool):
        result = original(state, tool)
        result["results"][0]["region"] = "West"
        return result

    monkeypatch.setattr(engine, "source", changed)
    r = ask(client, "Find the top region by revenue without West and show its top 2 products")
    assert reads(r) == [turn.SALES]
    assert r["verification"] == "unavailable" and not r["results"]


@pytest.mark.parametrize("names", ["West aur West", "Pune", "East aur South aur Central"])
def test_invalid_hinglish_plan(client, names):
    r = ask(client, f"{names} ko hata kar sabse kam revenue wala region aur uske top 2 products dikhao")
    assert r["route"] == "clarify" and not reads(r)


def test_filtered_review_all_steps(client, facts):
    totals = sums(facts, "region")
    first, second, third = sorted(totals, key=totals.get, reverse=True)[:3]
    upload(client, "targets.pdf", pdf(f"{third} target INR 554433"))
    r = ask(client, f"Find the highest revenue region leaving out {first} and {second}, "
            "compare it with last year, show its top 2 products and check its target in targets.pdf")
    assert reads(r) == [turn.SALES] * 3 + [turn.DOCS]
    assert r["verification"] == "evidence_checked" and len(r["results"]) == 2
    assert f"Top 2 products by revenue in {third}" in r["analysis"]
    assert "Year-over-year change" in r["analysis"] and "554433" in r["analysis"]


@pytest.mark.parametrize("prefix,months", [("", range(1, 13)), ("Q2 ", (4, 5, 6)), ("March ", (3,))])
def test_period_scope(client, facts, prefix, months):
    from datetime import date
    year = date.today().year - 1
    period = f"{prefix}{year}"
    selected = [r for r in facts if r["day"].year == year and r["day"].month in months
                and r["region"] not in {"East", "West"}]
    totals = sums(selected, "region")
    area = max(totals, key=totals.get)
    amounts = sums([r for r in selected if r["region"] == area], "product")
    reply = ask(client, f"Find the highest revenue region in {period} without East and West "
                "and show its top 3 products")
    assert reply["verification"] == "evidence_checked"
    assert f"{area} ({totals[area]:,.2f})" in reply["analysis"]
    assert reply["results"] == [{"product": p, "total_revenue": float(amounts[p])}
                                for p in sorted(amounts, key=lambda p: (-amounts[p], p))[:3]]


@pytest.mark.parametrize("prefix,months", [("", range(1, 13)), ("Q1 ", (1, 2, 3)), ("February ", (2,))])
def test_prior_period(client, facts, prefix, months):
    from datetime import date
    year = date.today().year - 1
    selected = [dict(r, year=str(r["day"].year)) for r in facts if r["day"].month in months and r["region"] != "East"]
    totals = sums([r for r in selected if r["day"].year == year], "region")
    area = min(totals, key=totals.get)
    expected = sums([r for r in selected if r["region"] == area], "year")
    reply = ask(client, f"Find the lowest revenue region excluding East in {prefix}{year} "
                "and compare it with last year")
    assert reply["results"] == [{"year": str(y), "total_revenue": float(expected[str(y)])}
                                for y in (year-1, year) if str(y) in expected]
    assert reply["verification"] == ("evidence_checked" if len(reply["results"]) == 2 else "partial")


@pytest.mark.parametrize("period", ["Q5 2025", "March", "Q1 2025 and Q2 2025", "March 2025 in 2024"])
def test_ambiguous_dates(client, period):
    r = ask(client, f"Find the top region by revenue in {period} and show its top 3 products")
    assert r["route"] == "clarify" and not reads(r)


def test_current_period_requires_clarification(client):
    from datetime import date
    r = ask(client, f"Show the highest revenue region in {date.today().year} and compare it with last year")
    assert r["route"] == "clarify" and not reads(r)


def test_leap_day_and_missing_period(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute

    def fixed(sql):
        if "2025-02-01" in sql:
            if "2024-02-01" in sql:
                assert "2024-03-01" in sql and "2025-03-01" in sql
                return [{"year": "2025", "total_revenue": 40.0}]
            return [{"region": "North", "total_revenue": 40.0}]
        return original(sql)

    monkeypatch.setattr(db, "execute", fixed)
    r = ask(client, "Find the top region by revenue in February 2025 and compare it with last year")
    assert r["verification"] == "partial"
    assert "2024-02-29" in r["analysis"] and "Change is unavailable" in r["analysis"]


def test_substituted_period_stops_chain(client, monkeypatch):
    from database import sales_query
    original = sales_query.compile_sales
    monkeypatch.setattr(sales_query, "compile_sales", lambda q: original(q.replace("Q2", "Q1")))
    r = ask(client, "Find the highest revenue region in Q2 2025 and show its top 2 products")
    assert reads(r) == [turn.SALES]
    assert r["verification"] == "unavailable" and not r["results"]


def test_inconsistent_total_stops_products(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector

    def inconsistent(sql):
        if "2024-01-01" in sql:
            return [{"year": "2024", "total_revenue": 10.0}, {"year": "2025", "total_revenue": 999.0}]
        return [{"region": "West", "total_revenue": 30.0}]

    monkeypatch.setattr(db, "execute", inconsistent)
    r = ask(client, "Find the top region by revenue in 2025, compare it with last year and show its top 3 products")
    assert reads(r) == [turn.SALES] * 2 and r["verification"] == "partial"
    assert "999" not in r["analysis"] and not r["results"]


@pytest.mark.parametrize("action,step,metric", [
    ("count its orders", "count_orders", "order_count"),
    ("show its units sold", "sum_units", "total_units"),
])
def test_volume_inherits_rank_scope(client, facts, action, step, metric):
    rows = [r for r in facts if r["quarter"] == "2025-Q2" and r["region"] != "East"]
    regions = sums(rows, "region")
    area = min(regions, key=regions.get)
    scoped = [r for r in rows if r["region"] == area]
    expected = len(scoped) if metric == "order_count" else sum(r["quantity"] for r in scoped)
    r = ask(client, f"Find the lowest revenue region without East in Q2 2025 and {action}", parallel=True)
    assert reads(r) == [turn.SALES] * 2
    assert r["results"] == [{metric: expected}] and area in r["analysis"]
    assert r["tool_plan"]["outcomes"] == {"rank_regions": "verified", step: "verified"}


def test_rank_volume_and_target(client, facts):
    area = winner(facts)
    rows = [r for r in facts if r["region"] == area]
    upload(client, "goals.pdf", pdf(f"{area} target INR 76252"))
    r = ask(client, "Find the highest revenue region, count its orders, show its units sold "
            "and check its target in goals.pdf")
    assert reads(r) == [turn.SALES] * 3 + [turn.DOCS]
    assert r["tool_plan"]["steps"] == ["rank_regions", "count_orders", "sum_units", "lookup_region_target"]
    assert list(r["tool_plan"]["outcomes"].values()) == ["verified"] * 4
    assert r["results"] == [{"total_units": sum(row["quantity"] for row in rows)}]
    assert f"{len(rows):,}" in r["analysis"] and "76252" in r["analysis"]


@pytest.mark.parametrize("action", [
    "count its orders in West", "show its units sold in 2024",
    "count its orders and show its order count",
    "count its orders, show its units sold, show its top 2 products and compare it with last year",
])
def test_invalid_volume_scope_clarifies_before_reads(client, action):
    r = ask(client, "Find the highest revenue region and " + action)
    assert r["route"] == "clarify" and not reads(r)


def test_volume_timeout_marks_remaining_steps(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = []

    def unavailable(sql):
        calls.append(sql)
        if "total_units" in sql:
            raise TimeoutError("private failure")
        return original(sql)

    monkeypatch.setattr(db, "execute", unavailable)
    r = ask(client, "Find the highest revenue region, count its orders, show its units sold "
            "and show its top 2 products")
    assert r["verification"] == "partial" and r["retries"] == 2
    assert len(calls) == 5 and len(set(calls)) == 3
    assert "order_count" in r["results"][0] and "private failure" not in str(r)
    assert r["tool_plan"]["outcomes"] == dict(rank_regions="verified", count_orders="verified",
                                              sum_units="unavailable", rank_products="skipped")


def test_tied_ranking_skips_volume(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    monkeypatch.setattr(db, "execute", lambda sql: [
        {"region": area, "total_revenue": 42} for area in ("East", "West")])
    r = ask(client, "Find the highest revenue region and show its order count")
    assert r["route"] == "clarify" and reads(r) == [turn.SALES]
    assert r["tool_plan"]["outcomes"] == {"rank_regions": "clarify", "count_orders": "skipped"}


def test_unverified_orders_stop_units(client, monkeypatch):
    engine = client.app.state.orchestrator
    original = engine.source

    def changed(state, tool):
        result = original(state, tool)
        if "order count" in state["question"]:
            result["results"][0]["order_count"] = 987654321
        return result

    monkeypatch.setattr(engine, "source", changed)
    r = ask(client, "Find the highest revenue region, count its orders and show its total units")
    assert reads(r) == [turn.SALES] * 2 and not r["retries"]
    assert r["verification"] == "partial" and "987654321" not in str(r)
    assert r["tool_plan"]["outcomes"] == dict(rank_regions="verified", count_orders="failed", sum_units="skipped")


def test_missing_units_do_not_replace_orders(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute

    def missing(sql):
        return [{"total_units": None}] if "total_units" in sql else original(sql)

    monkeypatch.setattr(db, "execute", missing)
    r = ask(client, "Find the highest revenue region and show its order count and show its units sold")
    assert r["verification"] == "partial" and "order_count" in r["results"][0]
    assert r["tool_plan"]["outcomes"]["sum_units"] == "no_evidence"


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("direction", ["highest", "lowest"])
def test_quarter_review_matches_raw_rows(client, facts, parallel, direction):
    rows = [r for r in facts if r["quarter"] == "2025-Q2" and r["region"] != "East"]
    totals = sums(rows, "region")
    area = (max if direction == "highest" else min)(totals, key=totals.get)
    selected = [r for r in rows if r["region"] == area]
    products = sums(selected, "product")
    r = ask(client, f"Find the {direction} revenue region without East in Q2 2025, "
            "count its orders, show its units sold and show its top 3 products", parallel=parallel)
    assert r["verification"] == "evidence_checked" and reads(r) == [turn.SALES] * 4
    assert f"{area} ({totals[area]:,.2f})" in r["analysis"]
    lines = r["analysis"].splitlines()
    assert f"{len(selected):,}" in lines
    assert f"{sum(row['quantity'] for row in selected):,}" in lines
    assert r["results"] == [{"product": p, "total_revenue": float(products[p])}
                            for p in sorted(products, key=lambda p: (-products[p], p))[:3]]
    assert all(status == "verified" for status in r["tool_plan"]["outcomes"].values())


@pytest.mark.parametrize("count,products_first", [(0, False), (1, False), (1, True)])
def test_conflicting_sales_counts_stop_review(client, monkeypatch, count, products_first):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute

    def changed(sql):
        if "order_count" in sql:
            return [{"order_count": count}]
        return original(sql)

    monkeypatch.setattr(db, "execute", changed)
    actions = ["count its orders", "show its top 3 products"]
    if products_first:
        actions.reverse()
    r = ask(client, "Find the highest revenue region, " + ", ".join(actions) + " and show its units sold",
            parallel=True)
    plan = r["tool_plan"]
    failed = "count_orders" if products_first or not count else "rank_products"
    assert r["verification"] == "partial" and not r["retries"]
    assert plan["outcomes"][failed] == "failed" and plan["outcomes"]["sum_units"] == "skipped"
    assert plan["read_metrics"][failed]["reason"] == "inconsistent_reads"
    assert not r["results"] and not r["sql"] and "Order count" not in r["analysis"]
    assert len(reads(r)) == (3 if count else 2)
