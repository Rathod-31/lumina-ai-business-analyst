"""Shared pytest fixtures."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DB_URL = "sqlite:///./sample_data/business.sqlite3"


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    from sample_data.generate import generate
    generate(url=DB_URL, reset=True)
    yield DB_URL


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
    return Orchestrator(PlannerAgent(), SQLAgent(conn, safety, default_semantic_layer()),
                        RAGAgent(FakeRAGPipeline()), AnalyticsAgent(),
                        VisualizationAgent(), ReportAgent())
