"""Semantic fallback tests use a deterministic local stand-in, no model download."""
import pytest

from agents.agents import PlannerAgent
from agents.intent import EXAMPLES, semantic_match
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client
from tools.turn import plan


class Local:
    provider = "sentence-transformers"
    model_name = "first"

    def __init__(self):
        self.batches = []
        self.queries = []

    def embed_batch(self, texts):
        self.batches.append(tuple(texts))
        return [[1, 0] if r == "analytics_focus" else [0, 1] for r, _ in EXAMPLES]

    def embed(self, text):
        self.queries.append(text)
        return [1, 0]


def test_cache_and_tool_score():
    planner = PlannerAgent()
    local = planner.embedder = Local()
    for q in ("Odd patterns?", "Unexpected movements?"):
        state = planner.run({"question": q})
        assert state["route"] == "analytics_focus"
        assert plan(state)["selection_score"] == 1
        assert "cosine" in state["route_reason"]
    assert len(local.batches) == 1 and len(local.queries) == 2
    assert not set(local.queries).intersection(local.batches[0])
    local.model_name = "another"
    semantic_match("different model", local)
    assert len(local.batches) == 2


def test_tie_does_not_default_to_document_or_llm():
    planner = PlannerAgent()
    planner.embedder = Local()
    planner.embedder.embed = lambda text: [1, 1]
    planner._llm_route_decision = lambda q: pytest.fail("unexpected model call")
    state = planner.run({"question": "Unclear pattern", "has_documents": True})
    assert state["route"] == "clarify" and plan(state)["tools"] == []


@pytest.mark.parametrize("vector", [[0, 0], [float("nan"), 1], [float("inf"), 2], [1], [-1, -1]])
def test_bad_or_weak_query(vector):
    local = Local()
    local.embed = lambda text: vector
    assert semantic_match("anything", local) is None


def test_explicit_route_and_nonlocal_provider_skip_embeddings():
    planner = PlannerAgent()
    local = planner.embedder = Local()
    assert planner.run({"question": "Revenue by region"})["route"] == "sql_only"
    local.provider = "remote"
    assert semantic_match("anything", local) is None
    assert not local.batches and not local.queries


@pytest.mark.parametrize("q,reference", [
    ("Kul bikri kitni hui?", "Total sales"),
    ("Pichle mahine kitni bikri hui?", "Sales last month"),
    ("West ki bikri batao", "Revenue in West"),
    ("Region wise bikri dikhao", "Sales by region"),
])
def test_bikri(client, q, reference):
    result = ask(client, q)
    assert result["verification"] == "evidence_checked"
    assert result["results"] == ask(client, reference, "reference")["results"]


@pytest.mark.parametrize("q", ["Mumbai bikri batao", "Pune ki bikri", "Kal ki bikri",
                               "What was our spend?", "How much income did East generate?"])
def test_unknown_scope(client, q):
    r = ask(client, q)
    assert r["route"] == "clarify" and not r["results"]
