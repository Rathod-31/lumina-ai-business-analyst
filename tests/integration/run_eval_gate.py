"""Eval gate for CI (Phase 9.3): exit non-zero if golden-dataset eval fails."""
from __future__ import annotations

import sys


def main() -> int:
    import argparse
    import json
    from pathlib import Path
    from tests.isolated_data import isolated_data

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Write machine-readable evaluation results")
    args = parser.parse_args()
    with isolated_data() as url:
        from tests.integration.eval_reliability import run
        legacy = smoke(url)
        report = run()
    report["smoke_passed"] = legacy == 0
    report["passed"] = report["passed"] and report["smoke_passed"]
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return int(not report["passed"])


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

    generate(url=url)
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
