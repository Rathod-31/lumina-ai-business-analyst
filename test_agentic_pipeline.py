"""Comprehensive Verification Script for Lumina Agentic AI Pipeline — 4 Business Routes + Off-Topic Redirect."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agents.agents import PlannerAgent
from graph.orchestrator import Orchestrator

print("=" * 80)
print("  LUMINA ANALYST — BUSINESS ONLY AI (4 ROUTES + OFF-TOPIC REDIRECT)")
print("=" * 80)

planner = PlannerAgent()

test_cases = [
    # 1. Database Questions (sql_only -> data_analysis)
    ("What is total revenue by region?", "sql_only", False),
    ("How many customers do we have?", "sql_only", False),

    # 2. Document Questions (rag_only -> document_qa)
    ("What is our Q3 revenue expansion strategy?", "rag_only", False),
    ("Summarize the cybersecurity compliance policy", "rag_only", False),

    # 3. Hybrid Questions (both -> hybrid_analysis)
    ("Compare actual revenue with Q3 target", "both", False),
    ("Show sales trends and explain based on roadmap", "both", False),

    # 4. Analytical Questions (analytics_focus -> advanced_analytics)
    ("Forecast revenue for next quarter", "analytics_focus", False),
    ("Detect anomalies in sales patterns", "analytics_focus", False),

    # 5. Off-Topic Non-Business Questions (off_topic redirect)
    ("What is machine learning?", "rag_only", True),  # default route fallback with off_topic=True
    ("Explain LangGraph to me", "sql_only", True),     # default route fallback with off_topic=True
]

print("\nQ# | QUESTION                         | EXPECTED ROUTE   | ACTUAL ROUTE   | OFF_TOPIC | STATUS")
print("-" * 88)

passed_count = 0

for i, (q, expected_route, expected_off_topic) in enumerate(test_cases, 1):
    state = {"question": q, "has_documents": True}
    state = planner.run(state)
    actual_route = state.get("route")
    is_off_topic = state.get("off_topic", False)

    if expected_off_topic:
        is_pass = is_off_topic
        status = "[PASS]" if is_pass else "[FAIL]"
    else:
        is_pass = (actual_route == expected_route) and not is_off_topic
        status = "[PASS]" if is_pass else f"[FAIL] (Got {actual_route})"

    if is_pass:
        passed_count += 1

    route_display = "off_topic" if is_off_topic else actual_route
    expected_display = "off_topic" if expected_off_topic else expected_route
    print(f"{i:2d} | {q:<32} | {expected_display:<16} | {route_display:<14} | {str(is_off_topic):<9} | {status}")

print("-" * 88)
print(f"VERIFICATION SCORE: {passed_count}/{len(test_cases)} ({passed_count/len(test_cases)*100:.1f}%)")
print("=" * 88)

assert passed_count == len(test_cases), f"{len(test_cases) - passed_count} tests failed!"
