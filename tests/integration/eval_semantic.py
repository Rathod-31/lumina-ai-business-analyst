"""Run the local-model routing benchmark with preinstalled MiniLM weights."""
from pathlib import Path

from agents.agents import PlannerAgent
from rag.embeddings.embedder import EmbeddingManager
from tools.turn import plan

CASES = {
    "rag_only": [
        "How long is our guarantee valid for?",
        "When will my warranty run out?",
        "How many vacation days am I entitled to?",
        "What qualifies for a refund?",
        "How much notice must we give to cancel?",
        "Warranty kab tak valid hai?",
    ],
    "analytics_focus": [
        "Can you spot irregular patterns in these figures?",
        "Estimate how much demand we might see in the future",
    ],
    "sql_only": [
        "South ki bikri kitni thi?",
        "Iss mahine ki bikri dikhao",
    ],
    "clarify": [
        "How much are we spending?",
        "What is my income?",
    ],
    "off_topic": [
        "Can you suggest a good film?",
        "When will my flight arrive?",
        "Write a recipe for soup",
        "What is the population of India?",
    ],
}


def evaluate():
    planner = PlannerAgent()
    planner.embedder = EmbeddingManager()
    if planner.embedder.provider not in {"sentence-transformers", "transformers"}:
        raise RuntimeError("A local semantic embedding provider is required")
    failures = []
    total = 0
    sources = Path(__file__).with_name("intent_sources.tsv").read_text(encoding="utf8")
    cases = [(route, q, True) for route, questions in CASES.items() for q in questions]
    for line in sources.splitlines():
        route, question = line.split("\t")
        cases.append((route, question, False))
    for available in (False, True):
        for expected, question, check_embedding in cases:
            total += 1
            result = planner.run({"question": question, "has_documents": available})
            selected = plan(result)
            needs_embedding = check_embedding and expected in {"analytics_focus", "rag_only"}
            if (result["route"] != expected
                    or (needs_embedding and not result.get("semantic_similarity"))
                    or (selected["tools"] and selected["selection_score"] < 0.5)
                    or (expected in {"off_topic", "clarify"} and selected["tools"])):
                failures.append((question, expected, result["route"], f"documents={available}"))
    print(f"Correct routes {total - len(failures)}/{total}")
    for case in failures:
        print(*case, sep=" | ")
    return not failures


if __name__ == "__main__":
    raise SystemExit(int(not evaluate()))
