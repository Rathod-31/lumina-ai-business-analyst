"""Run the offline planner regression set without calling external services."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from agents.agents import PlannerAgent


def evaluate(filename="intent_cases.tsv"):
    cases = Path(__file__).with_name(filename).read_text(encoding="utf8").splitlines()
    planner = PlannerAgent()
    totals, correct, mistakes = Counter(), Counter(), []
    for line in cases:
        expected, question = line.split("\t")
        with redirect_stdout(StringIO()):
            actual = planner.run({"question": question})["route"]
        totals[expected] += 1
        if actual == expected:
            correct[expected] += 1
        else:
            mistakes.append((question, expected, actual))
    return totals, correct, mistakes


if __name__ == "__main__":
    import sys
    totals, correct, mistakes = evaluate("intent_audit.tsv" if "--audit" in sys.argv else "intent_cases.tsv")
    for label in totals:
        print(label, correct[label], "/", totals[label])
    print("Overall", sum(correct.values()), "/", sum(totals.values()))
    for row in mistakes:
        print(*row, sep=" | ")
    raise SystemExit(int(bool(mistakes)))
