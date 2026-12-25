"""Run the local-model routing benchmark with preinstalled MiniLM weights."""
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
    for expected, questions in CASES.items():
        for question in questions:
            total += 1
            result = planner.run({"question": question})
            selected = plan(result)
            if result["route"] != expected or (
                expected in {"analytics_focus", "rag_only"}
                and (not result.get("semantic_similarity") or selected["selection_score"] < 0.5)
            ):
                failures.append((question, expected, result["route"]))
    print(f"Correct routes {total - len(failures)}/{total}")
    for case in failures:
        print(*case, sep=" | ")
    return not failures


if __name__ == "__main__":
    raise SystemExit(int(not evaluate()))
