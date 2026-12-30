import pytest

from agents.evidence_score import score
from api import main
from tests.integration.test_document_scope import client
from tests.integration.eval_reliability import run


def test_score_api_exposes_missing_inputs(client):
    payload = dict(question="What is the West budget?", answer="West budget is INR 400.")
    r = client.post("/api/eval/score", json=payload).json()
    assert r["relevance"] == 1
    assert all(r[k] is None for k in ("faithfulness", "completeness", "hallucination_detected",
                                       "overall_score", "context_precision", "context_recall"))


@pytest.mark.parametrize("answer,context", [
    ("Revenue increased 12%.", "Revenue decreased 12%."),
    ("The West budget is 10.", "The West budget is 11. The East budget is 10."),
    ("The office is open.", "The office is not open."),
    ("The margin is 5%.", "The margin is 5."),
    ("Cash flow is 3 million.", "Cash flow is 3 thousand."),
    ("The balance is -200.", "The balance is 200."),
    ("West 140 and East 170.", "West 170 and East 140."),
    ("West sales revenue was INR 100.", "East sales revenue was INR 100."),
])
def test_conflicts(answer, context):
    result = score("Check the claim", answer, context)
    assert result["unsupported_clauses"] == [1] and result["faithfulness"] == 0


def test_partial_support_and_missing_reference_claim():
    result = score("West budget?", "West budget is 4,200. East budget is 35.",
                   "West budget is 4200.", reference="West budget is 4200. East budget is 55.")
    assert result["faithfulness"] == result["completeness"] == .5
    assert result["unsupported_clauses"] == [2] and result["overall_score"] == .6667


def test_structured_rows_and_sources():
    result = score("West revenue", "West revenue 850", source_data=[{"region":"West","revenue":850}],
                   relevant_ids=["a", "b", "c"], retrieved_ids=["a", "a", "d"])
    assert result["faithfulness"] == 1 and result["context_precision"] == .5
    assert result["context_recall"] == .3333
    assert score("West revenue", "West revenue 850", relevant_ids=["a"], retrieved_ids=[])["context_recall"] == 0


def test_eval_history_is_account_scoped_and_minimal(client):
    body = dict(question="Revenue?", answer="Revenue reached 5050", context="Revenue reached 5050",
                reference="Revenue reached 5050")
    assert client.post("/api/eval/score", json=body).json()["overall_score"] == 1
    history = client.get("/api/eval/history")
    assert "5050" not in history.text and history.json()["evals"][0]["overall_score"] == 1
    client.app.dependency_overrides[main.get_current_user] = lambda: "bob"
    assert client.get("/api/eval/history").json()["evals"] == []


def test_invalid_input(client):
    for extra in [dict(answer="  "), dict(context="x. " * 501), dict(retrieved_ids=["x"])]:
        payload = dict(question="What is ROI?", answer="Return on investment")
        payload.update(extra)
        assert client.post("/api/eval/score", json=payload).status_code == 422


def test_offline_gate():
    report = run()
    assert report["passed"], report["failures"]
    assert report["turns"] == 22 and report["metrics"]["sql_execution"]["total"] == 6
    assert report["p95_ms"] >= report["p50_ms"] > 0
    assert report["tokens"] == 0 and report["estimated_usd"] == 0
