"""Eval gate for CI (Phase 9.3): exit non-zero if golden-dataset eval fails."""
from __future__ import annotations

import sys


def main() -> int:
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from tests.integration.eval_reliability import run
    import json

    with TemporaryDirectory() as folder:
        legacy = smoke("sqlite:///" + str(Path(folder) / "sample.db"))
    report = run()
    print(json.dumps(report, sort_keys=True))
    return int(bool(legacy) or not report["passed"])


def smoke(url) -> int:
    from database.connectors import make_connector
    from database.sql_safety import SQLSafetyValidator
    from database.semantic_layer import default_semantic_layer
    from agents.agents import (PlannerAgent, SQLAgent, RAGAgent, AnalyticsAgent,
                               VisualizationAgent, ReportAgent)
    from graph.orchestrator import Orchestrator
    from agents.evaluation import Evaluator, GoldenDataset
    from sample_data.generate import generate
    from types import SimpleNamespace

    generate(url=url, reset=True)
    conn = make_connector(url); conn.connect()

    class FakePipe:
        def run(self, q):
            return SimpleNamespace(answer="North fell in Q3 [1].",
                                   citations=[{"n": 1}], grounded=True)

    orch = Orchestrator(PlannerAgent(),
                        SQLAgent(conn, SQLSafetyValidator("sqlite"), default_semantic_layer()),
                        RAGAgent(FakePipe()), AnalyticsAgent(), VisualizationAgent(), ReportAgent())
    try:
        res = Evaluator(orch).run(GoldenDataset.sample())
    finally:
        conn.close()
    print(f"Eval pass_rate={res['pass_rate']:.2f} ({res['passed']}/{res['total']})")
    return 0 if res["pass_rate"] >= 0.66 else 1


if __name__ == "__main__":
    sys.exit(main())
