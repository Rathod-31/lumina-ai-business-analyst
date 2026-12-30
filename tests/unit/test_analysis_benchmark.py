"""Guard against treating a fast HTTP 200 as a correct answer."""
from decimal import Decimal

import pytest

from scripts.benchmark_analysis import valid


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
