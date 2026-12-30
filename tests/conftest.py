"""Shared pytest fixtures."""
from contextlib import ExitStack
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.isolated_data import isolated_data


# These legacy scripts perform live requests at import time. Run explicitly only.
collect_ignore = ["test_llm.py", "test_orchestrator.py", "test_sarvam.py", "test_traced_llm.py"]


def pytest_configure(config):
    # Fixture setup would be too late. Collection imports the global FastAPI app.
    stack = ExitStack()
    config.add_cleanup(stack.close)
    config.lumina_url = stack.enter_context(isolated_data())
    from sample_data.generate import generate
    generate(url=config.lumina_url)


@pytest.fixture(scope="session")
def seeded_db(pytestconfig):
    return pytestconfig.lumina_url


class FakeRAGPipeline:
    def run(self, question):
        return SimpleNamespace(answer="North revenue fell in Q3 per the report [1].",
                               citations=[{"n": 1, "source": "sample_report.pdf"}], grounded=True)


@pytest.fixture
def orchestrator(seeded_db):
    from database.connectors import make_connector
    from database.sql_safety import SQLSafetyValidator
    from database.semantic_layer import default_semantic_layer
    from agents.agents import (PlannerAgent, SQLAgent, RAGAgent, AnalyticsAgent,
                               VisualizationAgent, ReportAgent)
    from graph.orchestrator import Orchestrator
    conn = make_connector(seeded_db); conn.connect()
    safety = SQLSafetyValidator(dialect="sqlite", max_rows=1000)
    instance = Orchestrator(PlannerAgent(), SQLAgent(conn, safety, default_semantic_layer()),
                        RAGAgent(FakeRAGPipeline()), AnalyticsAgent(),
                        VisualizationAgent(), ReportAgent())
    try:
        yield instance
    finally:
        conn.close()
