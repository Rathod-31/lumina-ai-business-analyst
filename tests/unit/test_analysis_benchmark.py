"""Guard against treating a fast HTTP 200 as a correct answer."""
from decimal import Decimal

import pytest

from scripts.benchmark_analysis import check_answer, passage, valid


EXPECTED = ({"North": Decimal("1234.56"), "West": Decimal("420")}, "North", 7, 15)


def response(rows):
    return dict(route="sql_only", verification="evidence_checked", results=rows,
                row_count=len(rows), usage={"model_calls": 0})


def test_region_totals_must_match_every_group():
    north = dict(region="North", total_revenue=1234.56)
    west = dict(region="West", total_revenue=420)
    assert valid(response([west, north]), "regional", EXPECTED)
    assert not valid(response([north, north]), "regional", EXPECTED)
    assert not valid(response([north, dict(west, total_revenue=421)]), "regional", EXPECTED)


@pytest.mark.parametrize("change", [
    {"verification": "partial"}, {"results": [{"total_units": 7}]},
    {"analysis": "West (1,234.56)\n7"}, {"analysis": "North (1,234.56)\n17"},
    {"usage": {"model_calls": 1}}, {"row_count": 0},
    {"tool_plan": {"outcomes": {"rank_regions": "verified"}}},
])
def test_workflow_must_match_all_three_steps(change):
    data = response([{"total_units": 15}])
    data.update(analysis="North (1,234.56)\n7", tool_plan={"outcomes": {
        "rank_regions": "verified", "count_orders": "verified", "sum_units": "verified"}})
    assert valid(data, "workflow", EXPECTED)
    assert not valid({**data, **change}, "workflow", EXPECTED)


@pytest.mark.parametrize("kind", ["document", "hybrid"])
def test_same_filename_must_match_account_and_contents(kind):
    owner = ("doc-a", passage(0))
    hit = dict(doc_id=owner[0], source="plan.txt", page=1, chunk=owner[1])
    excerpt = f"[1] plan.txt (p. 1) — {owner[1]}"
    data = response([])
    data.update(route="rag_only", citations=[hit], analysis=excerpt, answer=excerpt, grounded=True)
    if kind == "hybrid":
        data.update(route="both", row_count=2,
                    results=[dict(region=k, total_revenue=v) for k, v in EXPECTED[0].items()],
                    analysis="Totals\n\n**From your documents**\n\n" + excerpt)
        assert not check_answer(dict(data, results=[]), kind, EXPECTED, owner)
    assert check_answer(data, kind, EXPECTED, owner)
    for change in [dict(doc_id="doc-b"), dict(source="other.txt"), dict(page=2), dict(chunk=passage(1))]:
        assert not check_answer(dict(data, citations=[dict(hit, **change)]), kind, EXPECTED, owner)
    assert not check_answer(dict(data, citations=[hit, hit]), kind, EXPECTED, owner)
    assert not check_answer(dict(data, analysis=data["analysis"] + passage(1)), kind, EXPECTED, owner)
    assert not check_answer(dict(data, usage={"model_calls": 1}), kind, EXPECTED, owner)


def test_private_passage_in_an_unrelated_field_is_rejected():
    rows = [dict(region=k, total_revenue=v) for k, v in EXPECTED[0].items()]
    data = response(rows)
    assert check_answer(data, "regional", EXPECTED, ("a", passage(0)))
    data["context_summary"] = [passage(1)]
    assert not check_answer(data, "regional", EXPECTED, ("a", passage(0)))
