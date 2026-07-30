"""Chart config generator + chart types (Phase 7.1).

Turns query rows into Chart.js/Plotly-ready config dicts, picking a sensible
chart type from the data shape.
"""
from __future__ import annotations

from typing import Any, Dict, List

CHART_TYPES = ["bar", "line", "pie", "scatter", "area"]


def choose_chart_type(rows: List[Dict[str, Any]], label_key: str, value_key: str) -> str:
    n = len(rows)
    if n <= 6:
        return "pie" if n <= 4 else "bar"
    if n <= 20:
        return "bar"
    return "line"


def chart_config(rows: List[Dict[str, Any]], title: str = "") -> Dict[str, Any]:
    if not rows:
        return {"type": "bar", "data": {"labels": [], "datasets": []}, "title": title}
    keys = list(rows[0].keys())
    label_key = keys[0]
    value_key = next((k for k in keys if isinstance(rows[0][k], (int, float))), keys[-1])
    ctype = choose_chart_type(rows, label_key, value_key)
    return {
        "type": ctype,
        "title": title,
        "data": {
            "labels": [str(r[label_key]) for r in rows],
            "datasets": [{"label": value_key, "data": [r[value_key] for r in rows]}],
        },
        "options": {"responsive": True, "plugins": {"legend": {"position": "top"}}},
    }
