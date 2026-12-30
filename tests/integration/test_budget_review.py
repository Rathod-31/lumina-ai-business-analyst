"""Compare sales and a single budget without guessing the currency or region."""
from decimal import Decimal

import pytest

from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, pdf, upload
from tests.integration.test_sales_accuracy import facts

QUESTION = "Compare database revenue by region with the budget in West.pdf"


@pytest.mark.parametrize("parallel", [False, True])
def test_budget_matches_content_not_filename(client, facts, parallel):
    upload(client, "West.pdf", pdf("Operations", "East budget INR 4930."))
    upload(client, "East.pdf", pdf("West budget INR 7260."))
    result = ask(client, QUESTION, parallel=parallel)
    assert result["route"] == "both" and result["verification"] == "evidence_checked"
    assert {r["region"] for r in result["results"]} == {r["region"] for r in facts}
    total = sum(Decimal(str(r["revenue"])) for r in facts if r["region"] == "East")
    text = result["analysis"]
    assert f"East revenue {total:,.2f}" in text and "budget INR 4930" in text
    assert "7260" not in text and "Incomplete comparison" not in text
    assert "currency" in text and "period" in text and "exceeds" not in text
    assert [(c["source"], c["page"]) for c in result["citations"]] == [("West.pdf", 2)]
    assert result["document_result"]["grounded"]


@pytest.mark.parametrize("pages", [
    ("Approved budget INR 4500.",), ("West budget INR 20 million.",),
    ("West budget INR 4500.", "West budget INR 9000."),
    ("West budget INR 4500 and East budget INR 3000.",),
])
def test_unsure_budget_cannot_be_assigned_to_filename(client, pages):
    upload(client, "West.pdf", pdf(*pages))
    result = ask(client, QUESTION)
    assert result["verification"] == "partial" and result["results"]
    assert "Cannot match" in result["analysis"] and "West revenue" not in result["analysis"]


def test_missing_budget_does_not_substitute_another_upload(client):
    upload(client, "West.pdf", pdf("West revenue by region was 752."))
    upload(client, "East.pdf", pdf("West budget INR 6500."))
    result = ask(client, QUESTION)
    assert result["verification"] == "partial" and not result["citations"]
    assert "6500" not in result["analysis"] and result["results"]


def test_sales_denied_keeps_only_the_authorized_passage(client, monkeypatch):
    upload(client, "West.pdf", pdf("West budget INR 4300."))
    monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "someone-else")
    result = ask(client, QUESTION)
    assert result["verification"] == "partial" and not result["results"]
    assert "4300" in result["analysis"] and "West revenue" not in result["analysis"]


def test_two_document_comparison_stays_document_only(client):
    upload(client, "West.pdf", pdf("West budget INR 4500."))
    upload(client, "East.pdf", pdf("East budget INR 3000."))
    result = ask(client, "Compare budget in West.pdf and East.pdf")
    assert result["route"] == "rag_only" and not result["results"]
    assert "1,500.00" in result["analysis"] and len(result["citations"]) == 2


def test_missing_named_file_does_not_use_similar_name(client):
    upload(client, "West.pdf", pdf("West budget INR 4300."))
    result = ask(client, QUESTION.replace("West.pdf", "Old West.pdf"))
    assert not result["citations"] and "4300" not in result["analysis"]


def test_only_exact_named_file_contributes(client):
    upload(client, "West.pdf", pdf("West budget INR 4300."))
    upload(client, "Old West.pdf", pdf("West budget INR 7220."))
    result = ask(client, QUESTION.replace("West.pdf", "Old West.pdf"))
    assert result["verification"] == "evidence_checked"
    assert "7220" in result["analysis"] and "4300" not in result["analysis"]


def test_ocr_amount_needs_review():
    from graph.verification import regional_budget
    state = dict(grounded=True, sales_metric={"metric": "total_revenue"},
                 citations=[dict(source="West.pdf", ocr=True, chunk="West budget INR 2300.")])
    note = regional_budget(state, [{"region": "West", "total_revenue": 4600}], "West.pdf")
    assert state["verification"] == "partial"
    assert "2300" not in note and "4,600" not in note
