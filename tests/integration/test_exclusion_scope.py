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
    "Show revenue leaving out West and West", "Show sales for all regions but Pune",
    "West aur East aur North ko hata kar baaki regions ki sales dikhao",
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


@pytest.mark.parametrize("question,first,second,grouped", [
    ("Show revenue leaving out West and South", "West", "South", False),
    ("Revenue by region without West and South", "West", "South", True),
    ("West aur East ko hata kar baaki regions ki sales dikhao", "West", "East", True),
    ("South aur North ke bina total sales batao", "South", "North", False),
    ("Show sales for all regions but Central and East", "Central", "East", False),
    ("Show total revenue without East and North", "East", "North", False),
])
def test_two_exclusions(client, facts, question, first, second, grouped):
    reply = ask(client, question)
    assert reply["verification"] == "evidence_checked", reply["analysis"]
    values = {}
    for row in facts:
        key = row["region"] if grouped else None
        if row["region"] not in {first, second}:
            values[key] = values.get(key, 0) + Decimal(str(row["revenue"]))
    assert len(reply["results"]) == len(values)
    assert {r.get("region"): r["total_revenue"] for r in reply["results"]} == {
        k: float(v) for k, v in values.items()}


@pytest.mark.parametrize("tail", [
    "East and North and West", "East and North or South", "East and Pune",
    "East and North plus Hardware", "East and North separately", "East and North, Pune",
])
def test_unclear_pair(client, tail):
    reply = ask(client, "Show revenue without " + tail)
    assert reply["route"] == "clarify" and not reply["sql"] and not reply["results"]


@pytest.mark.parametrize("wrong_scope", ["East", "East and South"])
def test_pair_substitution(orchestrator, monkeypatch, wrong_scope):
    plan = sales_query.compile_sales("Show revenue without " + wrong_scope)
    monkeypatch.setattr(sales_query, "compile_sales", lambda _: plan)
    reply = orchestrator.run("Show revenue without East and West")
    assert reply["verification"] == "failed" and not reply["results"]


def test_pair_and_document(client, facts):
    upload(client, "Central.txt", b"The warranty lasts 31 months.")
    reply = ask(client, "Show revenue by region without West and East and find warranty in Central.txt")
    assert reply["verification"] == "evidence_checked" and "31" in reply["analysis"]
    assert {row["region"] for row in reply["results"]} == {
        row["region"] for row in facts} - {"West", "East"}


def test_excluded_member_in_pair_results(orchestrator, monkeypatch):
    monkeypatch.setattr(orchestrator.sql_agent.connector, "execute",
                        lambda sql: [{"region": "West", "total_revenue": 12.0}])
    reply = orchestrator.run("Show revenue by region without East and West")
    assert reply["verification"] == "failed" and not reply["results"]
