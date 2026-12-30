"""Offline conversation tests against real session storage and FastAPI."""
import time

import pytest
from agents.intent import context, semantic_route
from api import main
from tests.integration.eval_intents import evaluate
from tests.integration.test_document_scope import client, upload


def ask(client, question, session="one", **extra):
    result = client.post("/api/analysis", json=dict(question=question, session_id=session, **extra))
    assert result.status_code == 200, result.text
    return result.json()


def test_regression_set():
    for filename, count in (("intent_cases.tsv", 120), ("intent_audit.tsv", 28)):
        totals, correct, misses = evaluate(filename)
        assert sum(totals.values()) >= count and totals == correct, misses


@pytest.mark.parametrize("q, route", [("Hi", "general"), ("Define revenue", "general"),
                                      ("Compare them", "clarify"), ("Why?", "clarify")])
def test_skip_data_agents(client, q, route):
    upload(client, "hello.txt", b"Private revenue estimate 8600")
    r = ask(client, q)
    assert r["route"] == route and r["answer"] and r["agents_used"] == ["Planner"]
    assert not any(r[k] for k in ("sql", "results", "citations", "sources", "confidence"))
    assert "8600" not in r["analysis"]


def test_general_chat_no_fake_performance(client):
    assert client.post("/api/chat/general", json={"question": "Explain profit"}).is_success
    assert client.post("/api/chat/general", json={"question": "Tell me a story"}).status_code == 503


def test_grouping_follow_up(client):
    r = ask(client, "Show total revenue by region")
    assert "region" in r["results"][0]
    follow = ask(client, "Ab product-wise?")
    assert follow["context_used"] and "product" in follow["results"][0]
    assert sum(row["total_revenue"] for row in r["results"]) == pytest.approx(
        sum(row["total_revenue"] for row in follow["results"]), abs=0.1)
    assert not ask(client, "What is revenue?")["context_used"]


def test_session_and_owner(client):
    ask(client, "Sales by product")
    assert ask(client, "By month?", "two")["route"] == "clarify"
    client.app.dependency_overrides[main.get_current_user] = lambda: "bob"
    assert ask(client, "By month?")["route"] == "clarify"
    client.app.dependency_overrides[main.get_current_user] = lambda: "alice"
    assert ask(client, "By month?")["context_used"]
    ask(client, "Total revenue", "default")
    assert ask(client, "By month?", "default")["route"] == "clarify"


def test_sse_context(client):
    ask(client, "Revenue by region")
    r = client.get("/api/analysis/stream", params={"question": "by product", "session_id": "one"})
    assert "event: done" in r.text and "product" in r.text
    assert ask(client, "By month?")["context_used"]


def test_expired_context():
    state = {"question": "And by month?"}
    previous = dict(question="Show sales", route="sql_only", context_time=time.time() - 1802)
    assert context(state, previous)["route"] == "clarify"


def test_file_follow_up_and_replacement(client):
    path = upload(client, "a.txt", b"Budget 893. Deadline Friday")
    upload(client, "b.txt", b"Budget 498. Deadline Tuesday")
    ask(client, "Budget in a.txt?")
    r = ask(client, "What is its deadline?")
    assert r["context_used"] and "Friday" in r["answer"] and "Tuesday" not in r["answer"]
    client.delete(path)
    upload(client, "a.txt", b"Deadline Sunday")
    assert ask(client, "What is its deadline?")["route"] == "clarify"


def test_multiple_sources(client):
    upload(client, "west.txt", b"Budget 791")
    upload(client, "east.txt", b"Budget 233")
    ask(client, "Compare budget in both files")
    assert ask(client, "What is its deadline?")["route"] == "clarify"


@pytest.mark.parametrize("parallel", [True, False])
def test_mixed_tasks(client, parallel):
    upload(client, "target.txt", b"Budget 963")
    r = ask(client, "Show revenue by region and find budget in target.txt", parallel=parallel)
    assert r["route"] == "both" and "region" in r["results"][0]
    assert "963" in r["analysis"] and r["grounded"]


def test_semantic_margin_and_unavailable():
    class Local:
        provider = "sentence-transformers"

        def embed_batch(self, texts):
            return [[0, 1], [1, 0], [1, 0], [0, 1]] + [[1, 0]] * (len(texts)-4)

    local = Local()
    assert semantic_route("brief", local) == "rag_only"
    local.embed_batch = lambda texts: [[1, 0]] * len(texts)
    assert semantic_route("ambiguous", local) is None
    local.embed_batch = lambda texts: [[float("nan"), 0]] * len(texts)
    assert semantic_route("invalid", local) is None
    assert semantic_route("offline", None) is None


def test_resolve_missing_metric(client):
    assert ask(client, "By product?")["route"] == "clarify"
    result = ask(client, "Total sales")
    assert result["context_used"] and "product" in result["results"][0]


def test_one_document_with_multiple_metrics(client):
    upload(client, "facts.txt", b"Sales 200. Orders 4.")
    result = ask(client, "Show sales and orders in the report")
    assert result["route"] == "rag_only" and not result["sql"]


def test_no_unrelated_rows_on_unknown_metric(client):
    result = ask(client, "Show profit by region")
    assert result["route"] == "clarify" and not result["results"]


def test_unavailable_validator_does_not_execute(orchestrator, monkeypatch):
    def unavailable(sql):
        raise RuntimeError("offline")

    monkeypatch.setattr(orchestrator.sql_agent.safety, "validate", unavailable)
    state = orchestrator.sql_agent.run({"question": "show revenue by region"})
    assert not state["sql_valid"] and not state["results"]


def test_month_and_metric_synonyms(client, seeded_db):
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(seeded_db.removeprefix("sqlite:///"))) as conn:
        amount = conn.execute("SELECT SUM(revenue) FROM sales WHERE strftime('%m', sale_date)='12'").fetchone()[0]
        buyers = conn.execute("SELECT COUNT(DISTINCT customer_id) FROM sales WHERE strftime('%m', sale_date)='03'").fetchone()[0]
    sales = ask(client, "How much did we sell in December?")
    assert sales["results"][0]["total_revenue"] == pytest.approx(amount)
    count = ask(client, "Count unique buyers in March")
    assert count["results"][0]["customer_count"] == buyers


def test_swap_central_region_not_combined(client):
    for question, region in [("Show revenue in North", "North"),
                             ("What about Central?", "Central"), ("And West?", "West")]:
        result = ask(client, question)
        assert result["verification"] == "evidence_checked"
        if region != "North":
            assert result["context_used"]
        assert result["results"] == ask(client, f"Show revenue in {region}", "reference")["results"]
