"""Wrong plans can be internally consistent. They must not reach the report."""
from dataclasses import replace

import pytest

from database import sales_query
from tests.integration.test_document_scope import client, upload
from tests.integration.test_conversation import ask


@pytest.mark.parametrize("question,substitute", [
    ("Revenue in North", "Total revenue"),
    ("Show revenue by region without North", "Revenue by region in North"),
    ("North ke alawa sabhi regions ki sales dikhao", "Revenue by region"),
    ("Show revenue for North or West separately", "Revenue for North and West"),
    ("Sirf Mumbai ki sales batao", "Total revenue"),
    ("Total revenue", "Revenue in North"),
    ("Show total revenue for mid market customers", "Total revenue"),
    ("Show revenue by product category", "Show revenue by product"),
    ("Show revenue by customer segment", "Show revenue by customer"),
    ("Average revenue by region", "Total revenue by region"),
    ("Total units sold", "Total revenue"),
    ("Show total revenue in January last year", "Revenue last year"),
    ("Show total revenue in Q1 this year", "Revenue this year"),
    ("Pichle mahine ka total revenue kitna tha?", "Total revenue"),
    ("Show the second highest region by revenue", "Highest region by revenue"),
    ("Top 3 products by revenue", "Bottom 3 products by revenue"),
    ("Top 3 products per region by revenue", "Top 3 products and regions by revenue"),
])
def test_wrong_interpretation(orchestrator, monkeypatch, question, substitute):
    plan = sales_query.compile_sales(substitute)
    monkeypatch.setattr(sales_query, "compile_sales", lambda q: plan)
    result = orchestrator.run(question)
    assert result["verification"] == "failed"
    assert not result["results"] and not result["sql"] and not result.get("sales_metric")
    assert not result["charts"] and not result["report"]
    assert "report" not in [s["step"] for s in result["execution_trace"]]


@pytest.mark.parametrize("q,before,after", [
    ("Revenue by region", "SUM(", "AVG("),
    ("Revenue in West", "'West'", "'East'"),
    ("Revenue in 2025", "2025-01-01", "2025-02-01"),
    ("Revenue by region", "r.id = s.region_id", "r.id = s.product_id"),
    ("Top 3 products by revenue", "LIMIT 3", "LIMIT 2"),
    ("Top 3 products per region by revenue", "PARTITION BY region", "PARTITION BY product"),
])
def test_wrong_sql_with_valid_labels(orchestrator, monkeypatch, q, before, after):
    plan = sales_query.compile_sales(q)
    assert before in plan.sql
    wrong = replace(plan, sql=plan.sql.replace(before, after))
    monkeypatch.setattr(sales_query, "compile_sales", lambda q: wrong)
    assert orchestrator.run(q)["verification"] == "failed"


@pytest.mark.parametrize("parallel", [False, True])
def test_changed_total_suppresses_hybrid_report(client, monkeypatch, parallel):
    upload(client, "plan.txt", b"West budget INR 8420")
    agent = client.app.state.orchestrator.analytics
    original = agent.run

    def changed(state):
        state["results"][0]["total_revenue"] = 123456789
        return original(state)

    monkeypatch.setattr(agent, "run", changed)
    r = ask(client, "Show revenue by region and find budget in plan.txt", parallel=parallel)
    assert r["verification"] == "failed" and not r["results"] and not r["sources"]
    assert not r["statistics"] and "123456789" not in str(r)


def test_filename_is_not_sales_scope(client):
    upload(client, "West.txt", b"Approved budget INR 8420")
    result = ask(client, "Compare database revenue by region with the budget in West.txt")
    assert result["route"] == "both" and result["verification"] in {"partial", "evidence_checked"}
    assert {r["region"] for r in result["results"]} == {"West", "East", "North", "South", "Central"}
    assert "8420" in result["analysis"]


def test_planner_runs_only_once(orchestrator, monkeypatch):
    compiler = sales_query.compile_sales
    calls = []

    def counted(q):
        calls.append(q)
        return compiler(q)

    monkeypatch.setattr(sales_query, "compile_sales", counted)
    result = orchestrator.run("Revenue by region")
    assert calls == ["Revenue by region"]
    assert result["verification"] == "evidence_checked" and "_sales_receipt" not in result


@pytest.mark.parametrize("q", ["Weekly revenue", "Revenue by region on weekends"])
def test_missing_calendar_constraint(orchestrator, q):
    r = orchestrator.run(q)
    assert r["verification"] == "failed" and not r["results"]


def test_mcp_rejects_mismatched_sales(orchestrator, monkeypatch):
    from graph.orchestrator import ReadUnavailable
    wrong = sales_query.compile_sales("Total revenue")
    monkeypatch.setattr(sales_query, "compile_sales", lambda q: wrong)
    with pytest.raises(ReadUnavailable):
        orchestrator.read_tool("Revenue in West", "alice", "sql_only")
