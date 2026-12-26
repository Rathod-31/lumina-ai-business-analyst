"""Check regional scope against source records, including the Phase 2.6 misses."""
from decimal import Decimal

import pytest

from database import sales_query
from tests.integration.test_conversation import ask
from tests.integration.test_document_scope import client, upload
from tests.integration.test_sales_accuracy import facts


@pytest.mark.parametrize("question,region,grouped", [
    ("Show revenue by region leaving out East", "East", True),
    ("Show revenue by region without East", "East", True),
    ("Show sales for all regions but West", "West", False),
    ("Show sales without West", "West", False),
    ("East ko hata kar baaki regions ki sales dikhao", "East", True),
    ("East ke alawa sabhi regions ki sales dikhao", "East", True),
    ("Show total revenue for all but Central", "Central", False),
    ("North ko hatakar baki regions ki sales batao", "North", True),
    ("South ke bina total sales dikhao", "South", False),
    ("Show revenue for East and South side by side", None, True),
])
def test_region_values(client, facts, question, region, grouped):
    reply = ask(client, question)
    included = ({row["region"] for row in facts} - {region}) if region else {"South", "East"}
    values = {r: sum(Decimal(str(row["revenue"])) for row in facts if row["region"] == r)
              for r in included}
    assert reply["verification"] == "evidence_checked"
    if grouped:
        assert len(reply["results"]) == len(values)
        assert {row["region"]: row["total_revenue"] for row in reply["results"]} == {
            name: float(v) for name, v in values.items()}
    else:
        assert reply["results"] == [{"total_revenue": float(sum(values.values()))}]


@pytest.mark.parametrize("q", [
    "Show revenue leaving out West and South", "Show sales for all regions but Pune",
    "West aur East ko hata kar baaki regions ki sales dikhao",
    "Show sales omitting North", "Revenue by region leaving out East without West",
    "Show sales for all regions but West and Hardware", "Show revenue leaving out West or Pune",
])
def test_ambiguous_request(client, q):
    reply = ask(client, q)
    assert reply["route"] == "clarify" and not reply["results"] and not reply["sql"]


@pytest.mark.parametrize("q,substitute", [
    ("Show revenue by region leaving out East", "Show revenue by region in East"),
    ("Show sales for all regions but West", "Show sales in West"),
    ("East ko hata kar baaki regions ki sales dikhao", "Show revenue by region without North"),
    ("Show sales for all but West", "Total sales"),
])
def test_wrong_plan_is_rejected(orchestrator, monkeypatch, q, substitute):
    wrong = sales_query.compile_sales(substitute)
    monkeypatch.setattr(sales_query, "compile_sales", lambda _: wrong)
    reply = orchestrator.run(q)
    assert reply["verification"] == "failed" and not reply["results"]


def test_wrong_rows_even_with_correct_sql(orchestrator, monkeypatch):
    monkeypatch.setattr(orchestrator.sql_agent.connector, "execute",
                        lambda sql: [{"region": "East", "total_revenue": 12.0}])
    reply = orchestrator.run("Show revenue by region without East")
    assert reply["verification"] == "failed" and not reply["results"]


def test_file_name_cannot_override_exclusion(client, facts):
    upload(client, "East.txt", b"The warranty lasts 29 months.")
    reply = ask(client, "Show revenue by region leaving out South and find warranty in East.txt")
    assert reply["verification"] == "evidence_checked" and "29" in reply["analysis"]
    assert {row["region"] for row in reply["results"]} == {r["region"] for r in facts} - {"South"}
