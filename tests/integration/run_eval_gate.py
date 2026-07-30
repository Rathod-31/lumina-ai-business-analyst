"""Eval gate for CI (Phase 9.3): exit non-zero if golden-dataset eval fails."""
from __future__ import annotations

import sys


def main() -> int:
    from database.connectors import make_connector
    from database.sql_safety import SQLSafetyValidator
    from database.semantic_layer import default_semantic_layer
    from agents.agents import (PlannerAgent, SQLAgent, RAGAgent, AnalyticsAgent,
                               VisualizationAgent, ReportAgent)
    from graph.orchestrator import Orchestrator
    from agents.evaluation import Evaluator, GoldenDataset
    from sample_data.generate import generate
    from types import SimpleNamespace

    url = "sqlite:///./sample_data/business.sqlite3"
    generate(url=url, reset=True)
    conn = make_connector(url); conn.connect()

    class FakePipe:
        def run(self, q):
            return SimpleNamespace(answer="North fell in Q3 [1].",
                                   citations=[{"n": 1}], grounded=True)

    orch = Orchestrator(PlannerAgent(),
                        SQLAgent(conn, SQLSafetyValidator("sqlite"), default_semantic_layer()),
                        RAGAgent(FakePipe()), AnalyticsAgent(), VisualizationAgent(), ReportAgent())
    res = Evaluator(orch).run(GoldenDataset.sample())
    print(f"Eval pass_rate={res['pass_rate']:.2f} ({res['passed']}/{res['total']})")
    return 0 if res["pass_rate"] >= 0.66 else 1


if __name__ == "__main__":
    sys.exit(main())
