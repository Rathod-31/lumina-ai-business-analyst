"""Dependent reads must be scoped to the verified winning region."""
from datetime import date
from decimal import Decimal

import pytest

from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, pdf, upload
from tests.integration.test_sales_accuracy import facts
from tools import turn


QUESTION = ("Find the highest revenue region, compare it with last year "
            "and check its target from the uploaded PDF.")


def winner(facts):
    return max({row["region"] for row in facts}, key=lambda region: sum(
        Decimal(str(row["revenue"])) for row in facts if row["region"] == region))


def reads(reply):
    return [s["step"] for s in reply["execution_trace"] if s["step"] in (turn.SALES, turn.DOCS)]


@pytest.mark.parametrize("parallel", [True, False])
def test_verified_dependencies(client, facts, parallel):
    area = winner(facts)
    upload(client, "goals.pdf", pdf("Company history", f"{area} revenue target INR 985400."))
    reply = ask(client, QUESTION, parallel=parallel)
    assert reply["tool_plan"]["mode"] == "sequential"
    assert reads(reply) == [turn.SALES, turn.SALES, turn.DOCS]
    assert reply["verification"] == "evidence_checked" and reply["grounded"]
    assert area in reply["analysis"] and "985400" in reply["analysis"]
    assert reply["citations"][0]["page"] == 2
    assert reply["citations"][0]["source"] == "goals.pdf"
    now = date.today()
    expected = []
    for year in (now.year - 1, now.year):
        values = [Decimal(str(row["revenue"])) for row in facts if row["region"] == area
                  and row["day"].year == year and (row["day"].month, row["day"].day) <= (now.month, now.day)]
        if values:
            expected.append({"year": str(year), "total_revenue": float(sum(values))})
    assert reply["results"] == expected
    assert "Year-over-year change" in reply["analysis"]


def test_missing_target_never_substitutes_another_region(client, facts):
    area = winner(facts)
    other = "East" if area != "East" else "West"
    upload(client, "plan.pdf", pdf(f"{other} target INR 999888."))
    reply = ask(client, QUESTION)
    assert reply["verification"] == "partial" and reply["results"]
    assert "999888" not in reply["analysis"] and not reply["citations"] and not reply["grounded"]


def test_choose_pdf_before_reads(client, facts):
    area = winner(facts)
    for name, amount in [("one.pdf", 111111), ("two.pdf", 222222)]:
        upload(client, name, pdf(f"{area} target INR {amount}."))
    reply = ask(client, QUESTION)
    assert reply["route"] == "clarify" and not reads(reply)
    named = ask(client, QUESTION.replace("the uploaded PDF", "two.pdf"))
    assert "222222" in named["analysis"] and "111111" not in named["analysis"]
    assert {c["source"] for c in named["citations"]} == {"two.pdf"}


def test_denied_first_step_stops(client, monkeypatch):
    upload(client, "plan.pdf", pdf("East target 88888"))
    monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "bob")
    reply = ask(client, QUESTION)
    assert reads(reply) == [turn.SALES]
    assert reply["verification"] == "unavailable" and not reply["results"] and not reply["citations"]


def test_compare_only(client, facts):
    reply = ask(client, "Show the top region by revenue and compare it to last year")
    assert reads(reply) == [turn.SALES, turn.SALES]
    assert reply["verification"] == "evidence_checked" and winner(facts) in reply["analysis"]


def test_no_file_preserves_verified_sales(client):
    reply = ask(client, QUESTION)
    assert reads(reply) == [turn.SALES, turn.SALES]
    assert reply["results"] and not reply["citations"] and reply["verification"] == "partial"


@pytest.mark.parametrize("step", [1, 2])
def test_changed_rows_halt_dependencies(client, monkeypatch, step):
    upload(client, "goals.pdf", pdf("East target INR 75000"))
    engine = client.app.state.orchestrator
    original = engine.source
    calls = []

    def modified(state, tool):
        calls.append(tool)
        result = original(state, tool)
        if len(calls) == step:
            result["results"][0]["total_revenue"] = 987123456
        return result

    monkeypatch.setattr(engine, "source", modified)
    reply = ask(client, QUESTION)
    assert calls == [turn.SALES] * step
    assert reply["verification"] in {"unavailable", "partial"}
    assert not reply["results"] and "987123456" not in str(reply)


def test_tie_halts_before_comparison(client, monkeypatch):
    connector = client.app.state.orchestrator.sql_agent.connector
    monkeypatch.setattr(connector, "execute", lambda sql: [
        {"region": area, "total_revenue": 100} for area in ("East", "West")])
    reply = ask(client, QUESTION)
    assert reply["route"] == "clarify" and reads(reply) == [turn.SALES]


def test_conflicting_targets(client, facts):
    area = winner(facts)
    upload(client, "conflict.pdf", pdf(f"{area} target INR 101", f"{area} target INR 202"))
    r = ask(client, QUESTION)
    assert r["verification"] == "partial" and not r["citations"]


def test_unsupported_scope(client):
    r = ask(client, QUESTION.replace("region,", "region in fiscal 2024,"))
    assert r["route"] == "clarify" and not reads(r)


def test_calendar_year_scopes_original_review(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    queries = []

    def record(sql):
        queries.append(sql)
        if len(queries) == 1:
            return [{"region": "North", "total_revenue": 30.0}]
        return [{"year": "2023", "total_revenue": 20.0}, {"year": "2024", "total_revenue": 30.0}]

    monkeypatch.setattr(db, "execute", record)
    upload(client, "goals.pdf", pdf("North target INR 85000"))
    r = ask(client, QUESTION.replace("region,", "region in 2024,"))
    assert r["verification"] == "evidence_checked" and "85000" in r["analysis"]
    assert reads(r) == [turn.SALES, turn.SALES, turn.DOCS]
    assert all("2024-01-01" in sql and "2025-01-01" in sql for sql in queries)
    assert "2023-01-01" in queries[1] and "2023-01-01" not in queries[0]
