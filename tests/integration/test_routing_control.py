"""An available document is not itself a request to read one."""
import pytest

from agents.agents import PlannerAgent
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, upload
from tools import turn


@pytest.mark.parametrize("available", [False, True])
@pytest.mark.parametrize("question,expected", [
    ("Who invented the telephone?", "off_topic"),
    ("What is the best time to visit Goa?", "off_topic"),
    ("How do I learn guitar?", "off_topic"),
    ("How many days of annual leave do we get?", "rag_only"),
    ("What is needed to get my money refunded?", "rag_only"),
    ("What is the notice period?", "rag_only"),
    ("Which numbers should I use?", "clarify"),
    ("What about the target?", "clarify"),
])
def test_same_intent_with_or_without_files(question, expected, available):
    state = PlannerAgent().run(dict(question=question, has_documents=available))
    assert state["route"] == expected
    planned = turn.plan(state)
    if expected == "rag_only":
        assert planned["tools"] == [turn.DOCS] and planned["selection_score"] >= .5
    else:
        assert planned["tools"] == []


def test_unrelated_chat_skips_all_reads(client, monkeypatch):
    upload(client, "training.txt", b"The training guide mentions guitar lessons.")
    monkeypatch.setattr(turn, "invoke", lambda *a: pytest.fail("unexpected read"))
    for q in ("How do I learn guitar?", "What about the target?"):
        r = ask(client, q)
        assert r["route"] in {"off_topic", "clarify"}
        assert not r["tool_plan"]["tools"] and not r["results"] and not r["citations"]


def test_named_source_wins(client):
    upload(client, "training.txt", b"The guitar instructor is Jasmine.")
    r = ask(client, "Who is the guitar instructor in training.txt?")
    assert r["grounded"] and "Jasmine" in r["analysis"]


def test_explicit_field_keeps_search(client):
    upload(client, "staff.txt", b"The annual leave entitlement is 24 days.")
    r = ask(client, "How many days of annual leave do we get?")
    assert r["grounded"] and "24" in r["analysis"]


def test_unscored_document_plan_is_stopped(client, monkeypatch):
    planner = client.app.state.orchestrator.planner
    monkeypatch.setattr(planner, "run", lambda s: dict(s, route="rag_only", route_scores={}))
    monkeypatch.setattr(turn, "invoke", lambda *a: pytest.fail("low confidence read"))
    r = ask(client, "What should I do?")
    assert r["route"] == "clarify" and not r["tool_plan"]["tools"]
