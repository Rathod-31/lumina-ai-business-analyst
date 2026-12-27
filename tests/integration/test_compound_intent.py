"""Check that each authorized read gets exactly its own request."""
import pytest

from agents.agents import PlannerAgent
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, upload
from tools import turn


@pytest.mark.parametrize("sales,doc,link,reverse", [
    ("Show revenue for North and West separately", "find budget in plan.txt", " and ", False),
    ("Show revenue between 2025-01-01 and 2025-06-30", "quote budget in plan.txt", " then ", False),
    ("Region wise sales dikhao", "plan.txt mein budget batao", " aur ", False),
    ("West ki sales dikhao", "plan.txt mein budget batao", " aur ", True),
    ("Show quantity by category", "find budget in plan.txt", " and ", False),
    ("Show units by region", "read plan.txt", "; ", True),
    ("Show sales for West and East combined", "find targets and budget in plan.txt", " and ", True),
])
def test_independent_clauses(sales, doc, link, reverse):
    question = link.join([doc, sales] if reverse else [sales, doc])
    r = PlannerAgent().run({"question": question})
    assert r["route"] == "both"
    assert (r["sql_question"], r["document_question"]) == (sales, doc)


@pytest.mark.parametrize("question,route", [
    ("Show revenue and units in the report", "rag_only"),
    ("Read the report and explain its revenue", "rag_only"),
    ("Read the report and quote revenue", "rag_only"),
    ("Read the policy and extract sales targets", "rag_only"),
    ("Summarize the policy and quote its sales target", "rag_only"),
    ("Show sales and orders in the report", "rag_only"),
    ("North aur West ki sales alag alag dikhao", "sql_only"),
    ("Show revenue for North and West separately", "sql_only"),
    ("Show revenue by region and count orders by month", "clarify"),
    ("Sales dikhao aur orders count karo", "clarify"),
    ("Predict sales and find budget in plan.txt", "clarify"),
    ("Show sales and find budget in plan.txt and count customers", "clarify"),
    ("Show revenue and find budget in plan.txt and summarize policy.pdf", "clarify"),
])
def test_shared_source_and_conflicts(question, route):
    state = PlannerAgent().run({"question": question})
    assert state["route"] == route
    assert not state.get("sql_question") and not state.get("document_question")


@pytest.mark.parametrize("parallel", [False, True])
def test_real_reads(client, parallel):
    upload(client, "South.txt", b"The budget is INR 4821.")
    r = ask(client, "Show revenue for North and West separately and find budget in South.txt",
            parallel=parallel)
    assert r["tool_plan"]["tools"] == [turn.SALES, turn.DOCS]
    assert r["verification"] == "evidence_checked"
    assert {x["region"] for x in r["results"]} == {"North", "West"}
    assert r["citations"][0]["source"] == "South.txt" and "4821" in r["analysis"]


def test_no_partial_execution(client):
    r = ask(client, "Sales dikhao aur uske orders count karo")
    assert r["route"] == "clarify" and not r["tool_plan"]["tools"]
    assert not r["results"] and not r["citations"]
