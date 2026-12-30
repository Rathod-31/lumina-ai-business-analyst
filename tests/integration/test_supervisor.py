"""End-to-end workflow checks with transient failures and deliberately stale answers."""
import json
from threading import Barrier

import pytest

from api import main
from database import system_db
from graph.approval import InvalidApproval
from tests.integration.test_document_scope import client, upload
from tests.integration.test_conversation import ask


def steps(state):
    return [t["step"] for t in state["execution_trace"]]


def test_graph_runtime(orchestrator):
    assert {"supervisor", "database", "hybrid", "verify", "report"} <= set(
        orchestrator.to_langgraph().get_graph().nodes)
    result = orchestrator.run("Revenue by region")
    assert steps(result) == ["supervisor", "sql", "analytics", "verify", "viz", "report"]
    assert result["verification"] == "evidence_checked"
    assert "revenue" not in json.dumps(result["execution_trace"]).lower()
    assert steps(orchestrator.run("Hello")) == ["supervisor"]


@pytest.mark.parametrize("failures, retries", [(1, 1), (2, 2), (3, 2)])
def test_read_recovery(orchestrator, monkeypatch, failures, retries):
    connector = orchestrator.sql_agent.connector
    original = connector.execute
    calls = []

    def transient(sql):
        calls.append(sql)
        if len(calls) <= failures:
            raise TimeoutError("internal details")
        return original(sql)

    monkeypatch.setattr(connector, "execute", transient)
    state = orchestrator.run("Revenue by product")
    assert len(calls) == retries + 1 and len(set(calls)) == 1
    assert state["retries"] == steps(state).count("retry") == retries
    assert bool(state["results"]) == (failures < 3)
    assert "internal details" not in state["analysis"]


def test_validation_is_not_retried(orchestrator, monkeypatch):
    monkeypatch.setattr(orchestrator.sql_agent.safety, "validate", lambda _: None)
    state = orchestrator.run("Revenue by product")
    assert state["verification"] == "unavailable" and steps(state).count("sql") == 1


def test_parallel_tasks_really_overlap(client, monkeypatch):
    upload(client, "plan.txt", b"Budget INR 8420")
    orch = client.app.state.orchestrator
    ready = Barrier(2, timeout=5)
    for agent in (orch.sql_agent, orch.rag_agent):
        original = agent.run

        def synchronized(state, original=original):
            ready.wait()
            return original(state)

        monkeypatch.setattr(agent, "run", synchronized)
    r = ask(client, "Show revenue by region and find budget in plan.txt", parallel=True)
    assert r["verification"] == "evidence_checked" and r["results"] and r["grounded"]
    assert {"hybrid", "rag", "sql", "verify"} <= set(steps(r))


def test_rebuild_unsubstantiated_number(orchestrator, monkeypatch):
    monkeypatch.setattr(orchestrator.analytics, "run", lambda s: dict(s, analysis="Revenue 987654321"))
    r = orchestrator.run("Total revenue by region")
    assert r["corrected"] and "987654321" not in r["analysis"]
    assert r["analysis"] == r["report"]["analysis"]


def test_bad_citation_blocks_publication(client, monkeypatch):
    upload(client, "paper.txt", b"Budget INR 785")
    agent = client.app.state.orchestrator.rag_agent
    original = agent.run

    def tamper(s):
        result = original(s)
        result["citations"][0]["chunk"] = "invented"
        return result

    monkeypatch.setattr(agent, "run", tamper)
    r = ask(client, "What is the budget in paper.txt?")
    assert r["verification"] == "failed" and not r["grounded"]
    assert not r["citations"] and "785" not in r["analysis"] and "report" not in steps(r)


def test_approval_is_bound_and_single_use(client):
    data = dict(question="Show revenue by region with personal data", session_id="review")
    pending = client.post("/api/analysis", json=data).json()
    assert pending["hitl_flag"] and steps(pending) == ["approval"] and not pending["results"]
    data.update(approval_id=pending["approval_id"], approve=True)
    for change in [dict(session_id="wrong"), dict(question="Show salary")]:
        assert client.post("/api/analysis", json={**data, **change}).status_code == 409
    client.app.dependency_overrides[main.get_current_user] = lambda: "bob"
    assert client.post("/api/analysis", json=data).status_code == 409
    client.app.dependency_overrides[main.get_current_user] = lambda: "alice"
    accepted = client.post("/api/analysis", json=data).json()
    assert not accepted["hitl_flag"] and "supervisor" in steps(accepted)
    assert client.post("/api/analysis", json=data).status_code == 409


def test_cancel_expire_and_resume(client):
    q = "What is the salary in this report?"
    token = ask(client, q)["approval_id"]
    cancelled = ask(client, q, approval_id=token, approve=False)
    assert cancelled["verification"] == "cancelled" and "rag" not in steps(cancelled)
    token = ask(client, q)["approval_id"]
    with system_db._get_connection() as conn:
        conn.execute("UPDATE pending_turns SET expires=0")
    assert client.post("/api/analysis", json=dict(question=q, session_id="one",
                       approval_id=token, approve=True)).status_code == 409
    with pytest.raises(InvalidApproval):
        client.app.state.orchestrator.run(q, resume=True)


def test_stream_pause(client):
    r = client.get("/api/analysis/stream", params={"question": "Read salary from file"})
    assert '"hitl_flag": true' in r.text and '"verification": "pending"' in r.text
    assert '"step": "rag"' not in r.text


def test_direct_graph_cannot_skip_confirmation(orchestrator):
    with pytest.raises(InvalidApproval):
        orchestrator.to_langgraph().invoke({"question": "Show salary"})


def test_retrieval_outage_is_not_empty_evidence(orchestrator, monkeypatch):
    def unavailable(state):
        raise TimeoutError

    monkeypatch.setattr(orchestrator.rag_agent, "run", unavailable)
    state = orchestrator.to_langgraph().invoke({"question": "Read my report", "route": "rag_only"})
    assert state["verification"] == "failed"
    assert "report" not in steps(state)
