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
