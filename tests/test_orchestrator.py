"""Test orchestrator - based on verify_setup.py working pattern."""
from types import SimpleNamespace
from database.connectors import make_connector
from database.sql_safety import SQLSafetyValidator
from database.semantic_layer import default_semantic_layer
from agents.agents import (
    PlannerAgent, SQLAgent, RAGAgent,
    AnalyticsAgent, VisualizationAgent, ReportAgent
)
from graph.orchestrator import Orchestrator

DB_URL = "sqlite:///./sample_data/business.sqlite3"

print("Setting up...")

# Database
conn = make_connector(DB_URL)
conn.connect()
print("  DB connected")

# Fake RAG pipeline (simple stub)
class FakeRAGPipeline:
    def run(self, q):
        return SimpleNamespace(
            answer="cited [1]",
            citations=[{"n": 1}],
            grounded=True
        )

# Create orchestrator with all 6 agents
orch = Orchestrator(
    PlannerAgent(),
    SQLAgent(
        conn,
        SQLSafetyValidator("sqlite"),
        default_semantic_layer()
    ),
    RAGAgent(FakeRAGPipeline()),
    AnalyticsAgent(),
    VisualizationAgent(),
    ReportAgent()
)
print("  Orchestrator ready")
print()

# Test questions
questions = [
    "total revenue by region",
    "Why did North region sales drop in Q3?",
    "Top 5 products by revenue",
]

for q in questions:
    print("=" * 60)
    print(f"Q: {q}")
    print("=" * 60)
    
    result = orch.run(q)
    
    print(f"Route:      {result.get('route', 'unknown')}")
    print(f"SQL valid:  {result.get('sql_valid', False)}")
    
    if result.get('sql'):
        print(f"SQL:        {result['sql'][:150]}")
    
    if result.get('report'):
        report = result['report']
        print(f"Row count:  {report.get('row_count', 0)}")
        print(f"Summary:    {str(report.get('summary', ''))[:200]}")
    
    if result.get('chart'):
        print(f"Chart type: {result['chart'].get('type', 'unknown')}")
    
    if result.get('answer'):
        print(f"Answer:     {str(result['answer'])[:200]}")
    
    print()

print("All questions processed successfully!")

