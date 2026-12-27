"""Check independent sales reads against source rows and observed execution."""
import json
from collections import Counter
from threading import Barrier

import pytest

from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client
from tests.integration.test_dynamic_review import sums
from tests.integration.test_regional_review import reads
from tests.integration.test_sales_accuracy import facts
from tools import turn

PAIR = "Show revenue by region and count orders by month"


@pytest.mark.parametrize("parallel", [True, False])
def test_independent_tables(client, facts, parallel):
    reply = ask(client, PAIR, parallel=parallel)
    assert reply["tool_plan"]["mode"] == ("parallel" if parallel else "sequential")
    assert reads(reply) == [turn.SALES] * 2
    assert reply["verification"] == "evidence_checked"
    first, second = reply["task_results"]
    assert {r["region"]: r["total_revenue"] for r in first["results"]} == {
        k: float(v) for k, v in sums(facts, "region").items()}
    assert {r["month"]: r["order_count"] for r in second["results"]} == Counter(r["month"] for r in facts)
    for task in (first, second):
        assert task["verification"] == "evidence_checked" and task["sql"]
        assert task["analysis"] in reply["analysis"]
    assert not reply["sql"] and not reply["results"]


def test_overlap_and_order(client, facts, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    barrier = Barrier(3, timeout=5)

    def overlap(sql):
        barrier.wait()
        return original(sql)

    monkeypatch.setattr(db, "execute", overlap)
    reply = ask(client, "Show revenue in East and count orders in West and show units in North", parallel=True)
    assert reply["verification"] == "evidence_checked"
    assert [t["results"] for t in reply["task_results"]] == [
        [{"total_revenue": float(sums(facts, "region")["East"])}],
        [{"order_count": sum(r["region"] == "West" for r in facts)}],
        [{"total_units": sum(r["quantity"] for r in facts if r["region"] == "North")}]]


def test_hinglish_scopes(client, facts):
    r = ask(client, "West ki sales dikhao aur East ke orders count karo")
    a, b = r["task_results"]
    assert a["results"] == [{"total_revenue": float(sums(facts, "region")["West"])}]
    assert b["results"] == [{"order_count": sum(x["region"] == "East" for x in facts)}]


def test_periods_stay_local(client, facts):
    r = ask(client, "Show sales in Q1 2025 and count orders in March 2025")
    first, second = r["task_results"]
    assert "2025-01-01" in first["sql"] and "2025-04-01" in first["sql"]
    assert second["results"] == [{"order_count": sum(x["month"] == "2025-03" for x in facts)}]


@pytest.mark.parametrize("question", [
    "Show sales and show its orders", "Show sales and count orders there",
    "Show sales and show revenue in Mumbai", "Show sales and show profit",
    "Show sales and count orders and show units and show revenue",
    "Show total sales and show total sales",
])
def test_reject_before_reads(client, question):
    r = ask(client, question)
    assert r["route"] == "clarify" and not reads(r)


def test_tampered_task_isolated(client, monkeypatch):
    engine = client.app.state.orchestrator
    original = engine.source

    def change(state, tool):
        result = original(state, tool)
        if "orders" in state["question"]:
            result["results"][0]["order_count"] = 987654321
        return result

    monkeypatch.setattr(engine, "source", change)
    r = ask(client, PAIR, parallel=True)
    assert r["verification"] == "partial" and "987654321" not in str(r)
    a, b = r["task_results"]
    assert a["results"] and not b["results"] and not b["sql"]
    assert b["verification"] == "failed"


def test_forbidden_tasks(client, monkeypatch):
    monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "someone_else")
    r = ask(client, PAIR, parallel=True)
    assert not r["task_results"] and not reads(r) and not r["results"]


def test_stream_matches(client):
    r = client.get("/api/analysis/stream", params={"question": PAIR, "parallel": True})
    final = json.loads(r.text.split("event: done\ndata: ")[1].splitlines()[0])
    assert len(final["task_results"]) == 2 and final["verification"] == "evidence_checked"
    assert final["tool_plan"]["mode"] == "parallel"


def test_explicit_sequence(client):
    r = ask(client, "Show revenue in East then count orders in West", parallel=True)
    assert r["verification"] == "evidence_checked" and r["tool_plan"]["mode"] == "sequential"


def test_unresolved_reference(client):
    r = ask(client, "Show sales and show its top 2 products")
    assert r["route"] == "clarify" and not reads(r)


def test_timeout_is_local(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute

    def fail_count(sql):
        if "order_count" in sql:
            raise TimeoutError
        return original(sql)

    monkeypatch.setattr(db, "execute", fail_count)
    r = ask(client, PAIR, parallel=True)
    assert r["verification"] == "partial" and r["retries"] == 1
    a, b = r["task_results"]
    assert a["results"] and not b["results"]
    assert [t["task"] for t in r["execution_trace"] if t["step"] == "retry"] == [2]


def test_unfiltered_hinglish(client, facts):
    r = ask(client, "Sales dikhao aur orders count karo")
    a, b = r["task_results"]
    assert a["results"] == [{"total_revenue": float(sum(sums(facts, "region").values()))}]
    assert b["results"] == [{"order_count": len(facts)}]
