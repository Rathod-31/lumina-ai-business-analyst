"""Render local JUnit and offline evaluation results as a GitHub job summary."""
import json
from pathlib import Path
from xml.etree import ElementTree


def main(folder=Path("results")):
    print("## Regression and evaluation\n")
    xml = folder / "tests.xml"
    if xml.exists():
        root = ElementTree.parse(xml).getroot()
        cases = list(root.iter("testcase"))
        failed = [case for case in cases if case.find("failure") is not None or case.find("error") is not None]
        skipped = sum(case.find("skipped") is not None for case in cases)
        print(f"Tests — {len(cases)-len(failed)-skipped} passed, {len(failed)} failed, {skipped} skipped.\n")
        for case in failed[:20]:
            print(f"- `{case.get('classname')}.{case.get('name')}`")
    else:
        print("JUnit report missing. Check the pytest step.\n")
    path = folder / "eval.json"
    if not path.exists():
        print("Evaluation report missing. Check the evaluation step.")
        return 1
    report = json.loads(path.read_text(encoding="utf-8"))
    print(f"\nEvaluation — {report['turns']} turns, {'passed' if report['passed'] else 'failed'}.\n")
    if not report["smoke_passed"]:
        print("- Routing smoke gate failed")
    for item in report["failures"][:20]:
        print(f"- {item['metric']} — {item['case']}")
    return int(not xml.exists() or not cases or bool(failed) or not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
