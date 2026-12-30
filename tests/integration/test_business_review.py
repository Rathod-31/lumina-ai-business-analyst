"""Authenticated analyst reviews. Expected values come directly from seed facts."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import secrets

import pytest

from api import access
from database import sales_query
from tests.integration.test_access import web
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import pdf, upload
from tests.integration.test_sales_accuracy import facts


@pytest.fixture
def analyst(web):
    password = secrets.token_urlsafe(24)
    access.provision("reviewer", "analyst", password)
    token = web.post("/api/auth/login", json={"username": "reviewer", "password": password})
    web.headers["Authorization"] = "Bearer " + token.raise_for_status().json()["access_token"]
    return web


def revenue(rows, dimension):
    totals = defaultdict(Decimal)
    for r in rows:
        totals[r[dimension]] += Decimal(str(r["revenue"]))
    return totals


@pytest.mark.parametrize("question,dimension,region,n,direction", [
    ("Which three customers spent the most in West?", "customer", "West", 3, -1),
    ("Which 5 customers spent the most in North?", "customer", "North", 5, -1),
    ("Which two customers spent the least in South?", "customer", "South", 2, 1),
    ("Show top three customers by revenue", "customer", None, 3, -1),
    ("Show the bottom four products by sales in East", "product", "East", 4, 1),
    ("What was our best month by revenue?", "month", None, 1, -1),
    ("What was our worst quarter by revenue?", "quarter", None, 1, 1),
    ("Show the top 3 months by revenue", "month", None, 3, -1),
    ("What was our best month by sales in North?", "month", "North", 1, -1),
])
def test_rankings(analyst, facts, question, dimension, region, n, direction):
    totals = revenue([r for r in facts if not region or r["region"] == region], dimension)
    order = sorted(totals, key=lambda k: (direction * totals[k], k))
    answer = ask(analyst, question)
    assert answer["verification"] == "evidence_checked", answer["analysis"]
    assert answer["results"] == [{dimension: k, "total_revenue": float(totals[k])} for k in order[:n]]


def test_sales_review(analyst, facts):
    today = date.today()
    last = today.replace(day=1) - timedelta(days=1)
    prior = [r for r in facts if r["month"] == last.strftime("%Y-%m")]
    month = ask(analyst, "Last month ka region wise revenue dikhao")
    assert month["verification"] == "evidence_checked"
    assert {r["region"]: Decimal(str(r["total_revenue"])) for r in month["results"]} == revenue(prior, "region")
    ytd = ask(analyst, "What is our year to date revenue?", "annual")
    current = [r for r in facts if today.replace(month=1, day=1) <= r["day"] <= today]
    assert ytd["verification"] == "evidence_checked"
    assert ytd["results"] == [{"total_revenue": float(sum(revenue(current, "region").values()))}]
    customers = ask(analyst, "How many unique customers bought Software in North?", "buyers")
    buyers = {r["customer_id"] for r in facts if r["region"] == "North" and r["category"] == "Software"}
    assert customers["results"] == [{"customer_count": len(buyers)}]


@pytest.mark.parametrize("question", [
    "How many orders were cancelled last month?",
    "Show pending orders by region", "How many orders were delivered last month?",
    "Which products had zero sales last month?", "Which products had no sales last month?",
    "How many customers placed more than 2 orders?",
    "Compare revenue in West for January with last year?",
    "What is the profit margin by category?",
])
def test_no_silent_filter_loss(analyst, question):
    answer = ask(analyst, question)
    assert answer["route"] == "clarify", answer["analysis"]
    assert not answer["results"] and not answer["sql"]


def test_document_grounding(analyst, facts):
    upload(analyst, "West.pdf", pdf("Operations", "West budget INR 9700."))
    upload(analyst, "East.pdf", pdf("East budget INR 4500."))
    hybrid = ask(analyst, "Show revenue by region and find budget in West.pdf", parallel=True)
    assert hybrid["route"] == "both" and hybrid["verification"] == "evidence_checked"
    assert {r["region"]: Decimal(str(r["total_revenue"])) for r in hybrid["results"]} == revenue(facts, "region")
    assert {(c["source"], c["page"]) for c in hybrid["citations"]} == {("West.pdf", 2)}
    assert "9700" in hybrid["analysis"] and "4500" not in hybrid["analysis"]
    east = ask(analyst, "What is the budget in East.pdf?", "east")
    assert "4500" in east["answer"] and "9700" not in east["answer"]
    missing = ask(analyst, "What is the tax rate in East.pdf?", "tax")
    assert missing["verification"] == "no_evidence" and not missing["citations"]


@pytest.mark.parametrize("question,wrong", [
    ("Which three customers spent the most in West?", "Top 1 customer by revenue in West"),
    ("What was our best month by revenue?", "Total revenue"),
    ("How many orders were cancelled last month?", "Order count last month"),
    ("Which products had zero sales last month?", "Sales by product last month"),
    ("What is our year to date revenue?", "Total revenue"),
])
def test_wrong_plan_blocked(orchestrator, monkeypatch, question, wrong):
    plan = sales_query.compile_sales(wrong)
    monkeypatch.setattr(sales_query, "compile_sales", lambda _: plan)
    response = orchestrator.run(question)
    assert response["verification"] == "failed" and not response["results"]


def test_same_month_comparison(analyst, facts):
    year = date.today().year - 1
    question = f"Compare revenue in West for December {year} with last year?"
    answer = ask(analyst, question)
    expected = defaultdict(Decimal)
    for r in facts:
        if r["region"] == "West" and r["day"].month == 12 and r["day"].year in (year-1, year):
            expected[str(r["day"].year)] += Decimal(str(r["revenue"]))
    assert answer["verification"] == "evidence_checked"
    assert answer["results"] == [{"year": k, "total_revenue": float(expected[k])} for k in sorted(expected)]
