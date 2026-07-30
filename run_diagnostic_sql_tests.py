"""Diagnostic verification script for SQLAgent and AnalyticsAgent.
Runs the exact 5 diagnostic test questions reported in the specification:
1. "What is total revenue in east region last 7 days?"
2. "Show me revenue for north region this month"
3. "How many orders in Q1 2025?"
4. "Top 5 products sold last month"
5. "Customers who spent more than 10000"
"""
from __future__ import annotations

import sys
from pathlib import Path

# Add project root to sys.path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from agents.agents import SQLAgent, AnalyticsAgent, PlannerAgent
from database.connectors import make_connector
from database.sql_safety import SQLSafetyValidator
from config.settings import settings


def run_diagnostic():
    # Setup connector & safety
    db_url = settings.SQLITE_URL
    connector = make_connector(db_url)
    connector.connect()

    safety = SQLSafetyValidator(
        dialect="sqlite",
        max_rows=100,
        timeout_seconds=10.0,
    )

    # Initialize LLM manager if available, else None (will use smart keyword fallback)
    llm_manager = None
    try:
        from llm.manager import LLMManager, build_default_chain
        clients = build_default_chain()
        if clients:
            llm_manager = LLMManager(clients=clients)
            print("[diagnostic] LLMManager loaded successfully")
        else:
            print("[diagnostic] No LLM clients available, testing with keyword fallback")
    except Exception as e:
        print(f"[diagnostic] LLM setup exception: {e}")

    sql_agent = SQLAgent(connector=connector, safety=safety, llm=llm_manager)
    analytics_agent = AnalyticsAgent(llm=llm_manager)

    test_questions = [
        "What is total revenue in east region last 7 days?",
        "Show me revenue for north region this month",
        "How many orders in Q1 2025?",
        "Top 5 products sold last month",
        "Customers who spent more than 10000",
    ]

    print("=" * 80)
    print("DIAGNOSTIC TEST RESULTS: SQL AGENT + ANALYTICS AGENT")
    print("=" * 80)

    for idx, q in enumerate(test_questions, start=1):
        state = {"question": q, "route": "sql_only"}
        
        # 1. SQL Generation & Execution
        state = sql_agent.run(state)
        
        # 2. Analytics Answer Generation
        state = analytics_agent.run(state)
        
        sql_gen = state.get("sql", "N/A")
        rows = state.get("results", [])
        answer = state.get("analysis", "N/A")

        print(f"\n--- TEST {chr(64 + idx)} ---")
        print(f"1. Question sent : {q}")
        print(f"2. SQL generated : {sql_gen}")
        print(f"3. Rows returned : {len(rows)}")
        if rows and len(rows) <= 5:
            print(f"   Row data     : {rows}")
        elif rows:
            print(f"   Sample row 1 : {rows[0]}")
        print(f"4. Answer given  : {answer}")
        print("-" * 50)

if __name__ == "__main__":
    run_diagnostic()
