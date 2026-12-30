"""Exercise session-scoped clarification and bounded regional recovery."""
from collections import Counter

import pytest

from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, pdf, upload
from tests.integration.test_regional_review import QUESTION, reads, winner
from tests.integration.test_sales_accuracy import facts
from tools import turn


def test_clarify_then_select(client, facts):
    area = winner(facts)
    upload(client, "one.pdf", pdf(f"{area} target INR 12345"))
    upload(client, "two.pdf", pdf(f"{area} target INR 54321"))
    prompt = ask(client, QUESTION)
    assert prompt["route"] == "clarify" and not reads(prompt)
    wrong = ask(client, "Use missing.pdf")
    assert wrong["route"] == "clarify" and not reads(wrong)
    reply = ask(client, "Use two.pdf")
    assert reply["context_used"] and reads(reply) == [turn.SALES, turn.SALES, turn.DOCS]
    assert reply["grounded"] and "54321" in reply["analysis"] and "12345" not in reply["analysis"]


def test_missing_pdf_resumes_only_lookup(client, facts):
    area = winner(facts)
    initial = ask(client, QUESTION)
    assert initial["verification"] == "partial" and len(initial["results"]) == 2
    upload(client, "new goals.pdf", pdf(f"{area} target INR 78621"))
    other = ask(client, "Use new goals.pdf", "other")
    assert not other["context_used"]
    reply = ask(client, "Use new goals.pdf")
    assert reply["context_used"] and reads(reply) == [turn.DOCS]
    assert not reply["results"] and reply["grounded"] and "78621" in reply["analysis"]
    assert not ask(client, "Use new goals.pdf")["context_used"]


def test_lost_sales_permission_blocks_continuation(client, facts, monkeypatch):
    area = winner(facts)
    ask(client, QUESTION)
    upload(client, "goal.pdf", pdf(f"{area} target INR 567321"))
    monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "bob")
    r = ask(client, "Use goal.pdf")
    assert not reads(r) and not r["citations"] and not r["results"]
    assert "567321" not in r["analysis"]


def test_retry_once_only_on_failed_step(client, monkeypatch):
    conn = client.app.state.orchestrator.sql_agent.connector
    original = conn.execute
    calls = Counter()

    def temporary(sql):
        calls[sql] += 1
        if len(calls) == 2 and calls[sql] == 1:
            raise TimeoutError
        return original(sql)

    monkeypatch.setattr(conn, "execute", temporary)
    r = ask(client, "Find the highest revenue region and compare it with last year")
    assert r["verification"] == "evidence_checked" and r["retries"] == 1
    assert list(calls.values()) == [1, 2]
    metrics = r["tool_plan"]["read_metrics"]
    assert metrics["rank_regions"]["retries"] == 0
    assert metrics["compare_year_to_date"]["retries"] == 1
    assert metrics["compare_year_to_date"]["reason"] is None


def test_workflow_shares_retry_budget(client, monkeypatch):
    conn = client.app.state.orchestrator.sql_agent.connector
    original = conn.execute
    calls = Counter()

    def unstable(sql):
        calls[sql] += 1
        if len(calls) > 1 or calls[sql] < 2:
            raise TimeoutError("internal diagnostic")
        return original(sql)

    monkeypatch.setattr(conn, "execute", unstable)
    r = ask(client, QUESTION)
    assert list(calls.values()) == [2, 2] and r["retries"] == 2
    assert r["verification"] == "partial" and r["results"][0]["region"]
    assert "Highest revenue" in r["analysis"] and "internal diagnostic" not in str(r)
    assert reads(r) == [turn.SALES, turn.SALES]


def test_no_retry_permanent_failure(client, monkeypatch):
    conn = client.app.state.orchestrator.sql_agent.connector
    calls = []

    def permanent(sql):
        calls.append(sql)
        raise ValueError("private error")

    monkeypatch.setattr(conn, "execute", permanent)
    r = ask(client, QUESTION)
    assert len(calls) == 1 and not r["retries"] and not r["results"]
    assert "private error" not in str(r)


def test_wrong_region_then_correct_file(client, facts):
    area = winner(facts)
    other = "East" if area != "East" else "West"
    ask(client, QUESTION)
    upload(client, "unrelated.pdf", pdf(f"{other} target INR 54321"))
    partial = ask(client, "Use unrelated.pdf")
    assert reads(partial) == [turn.DOCS] and not partial["citations"]
    upload(client, "correct.pdf", pdf(f"{area} target INR 11221"))
    reply = ask(client, "correct.pdf")
    assert reads(reply) == [turn.DOCS] and "11221" in reply["analysis"]


def test_expired_request_cannot_continue(client, monkeypatch):
    from graph import regional_review
    ask(client, QUESTION)
    monkeypatch.setattr(regional_review, "ACTIVE", -1)
    assert not ask(client, "Use missing.pdf")["context_used"]


@pytest.mark.parametrize("parallel,join,continue_read", [
    (True, "and", True), (True, "and then", False), (False, "and", False),
])
def test_volume_recovery_respects_dependencies(client, facts, monkeypatch, parallel, join, continue_read):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = Counter()

    def read(sql):
        calls[sql] += 1
        if "order_count" in sql:
            raise TimeoutError("private diagnostic")
        return original(sql)

    monkeypatch.setattr(db, "execute", read)
    question = f"Find the highest revenue region, count its orders {join} show its units sold"
    r = ask(client, question, parallel=parallel)
    assert r["verification"] == "partial" and r["retries"] == 2
    assert "private diagnostic" not in str(r)
    plan = r["tool_plan"]
    assert plan["outcomes"]["count_orders"] == "unavailable"
    summaries = [t for t in r["execution_trace"] if t.get("kind") == "regional_summary"]
    assert [t["operation"] for t in summaries] == plan["steps"]
    assert summaries[1]["status"] == "unavailable · transient failure · 2 retries"
    assert summaries[1]["duration_ms"] == plan["read_metrics"]["count_orders"]["duration_ms"]
    metrics = plan["read_metrics"]
    assert metrics["count_orders"]["reason"] == "transient_failure"
    assert metrics["count_orders"]["duration_ms"] > 0
    assert metrics["count_orders"]["retries"] == 2
    assert sum(m["retries"] for m in metrics.values()) == r["retries"]
    if continue_read:
        assert metrics["sum_units"]["reason"] is None
        assert list(calls.values()) == [1, 3, 1]
        area = winner(facts)
        assert r["results"] == [{"total_units": sum(row["quantity"] for row in facts if row["region"] == area)}]
        assert plan["outcomes"]["sum_units"] == "verified"
        assert plan["depends_on"]["sum_units"] == ["rank_regions"]
        assert "Remaining steps skipped" not in r["analysis"]
    else:
        assert list(calls.values()) == [1, 3]
        assert plan["outcomes"]["sum_units"] == "skipped"
        assert metrics["sum_units"] == dict(duration_ms=None, retries=0, reason="dependency_failed")
        assert plan["depends_on"]["sum_units"] == ["count_orders"]


def test_independent_pdf_after_two_failed_reads(client, facts, monkeypatch):
    area = winner(facts)
    upload(client, "goals.pdf", pdf(f"{area} target INR 314159"))
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = Counter()

    def read(sql):
        calls[sql] += 1
        if len(calls) > 1:
            raise TimeoutError
        return original(sql)

    monkeypatch.setattr(db, "execute", read)
    r = ask(client, "Find the highest revenue region, compare it with last year, count its orders "
            "and check its target in goals.pdf", parallel=True)
    assert list(calls.values()) == [1, 3, 1] and r["retries"] == 2
    assert r["verification"] == "partial" and r["grounded"] and "314159" in r["analysis"]
    assert r["results"][0]["region"] == area
    assert reads(r) == [turn.SALES] * 3 + [turn.DOCS]
    assert r["tool_plan"]["outcomes"] == dict(rank_regions="verified", compare_year_to_date="unavailable",
                                              count_orders="unavailable", lookup_region_target="verified")


@pytest.mark.parametrize("failure", ["rank", "changed", "denied"])
def test_hard_stops_even_with_independent_reads(client, facts, monkeypatch, failure):
    upload(client, "goals.pdf", pdf(f"{winner(facts)} target INR 334456"))
    engine = client.app.state.orchestrator
    original = engine.source
    calls = []

    def read(state, tool):
        calls.append(tool)
        if failure == "denied" and len(calls) == 2:
            monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "")
        result = original(state, tool)
        if failure == "rank" and len(calls) == 1:
            result["results"][0]["total_revenue"] = 123456789
        if failure == "changed" and len(calls) == 2:
            result["results"][0]["order_count"] = 123456789
        return result

    monkeypatch.setattr(engine, "source", read)
    r = ask(client, "Find the highest revenue region, count its orders, show its units sold "
            "and check its target in goals.pdf", parallel=True)
    assert calls == [turn.SALES] * (1 if failure == "rank" else 2)
    assert "123456789" not in str(r) and not r["citations"]
    metrics = r["tool_plan"]["read_metrics"]
    failed = "rank_regions" if failure == "rank" else "count_orders"
    assert metrics[failed]["reason"] == ("access_denied" if failure == "denied" else "verification_failed")
    assert r["tool_plan"]["outcomes"]["lookup_region_target"] == "skipped"


def test_access_loss_before_recovery_stops_pdf(client, facts, monkeypatch):
    upload(client, "goals.pdf", pdf(f"{winner(facts)} target INR 778899"))
    engine = client.app.state.orchestrator
    db = engine.sql_agent.connector
    original, check = db.execute, engine.check

    def read(sql):
        if "order_count" in sql:
            raise TimeoutError
        return original(sql)

    def revoke_after_timeout(state):
        result = check(state)
        if result.get("retryable"):
            monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "")
        return result

    monkeypatch.setattr(db, "execute", read)
    monkeypatch.setattr(engine, "check", revoke_after_timeout)
    r = ask(client, "Find the highest revenue region, count its orders and check its target in goals.pdf",
            parallel=True)
    assert reads(r) == [turn.SALES] * 2 and "778899" not in str(r)
    assert r["tool_plan"]["read_metrics"]["lookup_region_target"]["reason"] == "access_denied"
    assert r["tool_plan"]["outcomes"]["lookup_region_target"] == "skipped"


@pytest.mark.parametrize("stream", [False, True])
def test_regional_read_metrics(client, stream):
    import json
    question = "Find the highest revenue region and count its orders"
    if stream:
        response = client.get("/api/analysis/stream", params={"question": question})
        r = json.loads(response.text.split("event: done\ndata: ")[1].splitlines()[0])
    else:
        r = ask(client, question)
    metrics = r["tool_plan"]["read_metrics"]
    assert list(metrics) == ["rank_regions", "count_orders"]
    assert [t["step"] for t in r["execution_trace"] if t.get("kind") == "regional_summary"] == [
        "Region ranking", "Order count"]
    for step, item in metrics.items():
        assert item["duration_ms"] >= 0 and item["retries"] == 0 and item["reason"] is None
        assert any(t["step"] == "verify" and t.get("operation") == step for t in r["execution_trace"])


def test_missing_pdf_has_no_fabricated_duration(client):
    r = ask(client, QUESTION)
    metric = r["tool_plan"]["read_metrics"]["lookup_region_target"]
    assert metric == dict(duration_ms=None, retries=0, reason="missing_pdf")
    assert reads(r) == [turn.SALES, turn.SALES]


def test_access_lost_after_verified_rank_stops_target(client, facts, monkeypatch):
    upload(client, "goals.pdf", pdf(f"{winner(facts)} target INR 334456"))
    engine = client.app.state.orchestrator
    check = engine.check

    def revoke(state):
        result = check(state)
        if result.get("sales_metric"):
            monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "")
        return result

    monkeypatch.setattr(engine, "check", revoke)
    r = ask(client, "Find the highest revenue region and check its target in goals.pdf", parallel=True)
    assert reads(r) == [turn.SALES] and not r["citations"] and "334456" not in str(r)
    assert r["verification"] == "unavailable" and not r["results"] and not r["sql"]
    assert r["tool_plan"]["outcomes"]["lookup_region_target"] == "skipped"
    assert r["tool_plan"]["read_metrics"]["lookup_region_target"]["reason"] == "access_denied"


@pytest.mark.parametrize("outage", [False, True])
def test_final_check_withholds_completed_review(client, facts, monkeypatch, outage):
    import sqlite3
    from api import access

    upload(client, "goals.pdf", pdf(f"{winner(facts)} target INR 445566"))
    engine = client.app.state.orchestrator
    check = engine.check

    def unavailable(user):
        raise sqlite3.OperationalError("private role diagnostic")

    def change_after_document(state):
        result = check(state)
        if result["route"] == "rag_only":
            if outage:
                monkeypatch.setattr(access, "role", unavailable)
            else:
                monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "")
        return result

    monkeypatch.setattr(engine, "check", change_after_document)
    r = ask(client, "Find the highest revenue region and check its target in goals.pdf")
    assert reads(r) == [turn.SALES, turn.DOCS]
    assert r["verification"] == "unavailable" and not r["results"] and not r["sql"]
    assert not r["grounded"] and not r["citations"] and "445566" not in str(r)
    assert "private role diagnostic" not in str(r)
    plan = r["tool_plan"]
    assert set(plan["outcomes"].values()) == {"withheld"}
    reason = "access_unavailable" if outage else "access_denied"
    assert all(m["reason"] == reason for m in plan["read_metrics"].values())
