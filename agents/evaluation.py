"""Eval-driven development (Phase 5.21) + feedback flywheel (5.22)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass
class GoldenItem:
    question: str
    expected_route: Optional[str] = None
    must_include: List[str] = field(default_factory=list)


class GoldenDataset:
    def __init__(self, items: Optional[List[GoldenItem]] = None) -> None:
        self.items = items or []

    def add(self, item: GoldenItem) -> None:
        self.items.append(item)

    @classmethod
    def sample(cls) -> "GoldenDataset":
        return cls([
            GoldenItem("What is total revenue by region?", "sql_only", ["revenue"]),
            GoldenItem("Why did North revenue drop in Q3?", "both", []),
            GoldenItem("Explain the outlook from the report", "rag_only", []),
        ])


class Evaluator:
    """Runs the orchestrator on golden items; scores route + trajectory."""
    def __init__(self, orchestrator: Any, judge: Optional[Callable[[str, GoldenItem], bool]] = None) -> None:
        self.orch = orchestrator
        self.judge = judge

    def run(self, dataset: GoldenDataset) -> Dict[str, Any]:
        passed = 0
        details = []
        for i, item in enumerate(dataset.items):
            state = self.orch.run(item.question, thread_id=f"eval-{i}")
            route_ok = item.expected_route is None or state.get("route") == item.expected_route
            report_text = str(state.get("report", "")) + str(state.get("analysis", ""))
            include_ok = all(w.lower() in report_text.lower() for w in item.must_include)
            judge_ok = self.judge(report_text, item) if self.judge else True
            ok = route_ok and include_ok and judge_ok
            passed += ok
            details.append({"q": item.question, "route_ok": route_ok,
                            "include_ok": include_ok, "ok": ok})
        return {"passed": passed, "total": len(dataset.items),
                "pass_rate": passed / max(1, len(dataset.items)), "details": details}


class FeedbackStore:
    """Thumbs up/down -> growing few-shot example store (5.22)."""
    def __init__(self) -> None:
        self.examples: List[dict] = []

    def record(self, question: str, answer: str, positive: bool) -> None:
        if positive:
            self.examples.append({"question": question, "answer": answer})

    def few_shot(self, n: int = 3) -> List[dict]:
        return self.examples[-n:]
