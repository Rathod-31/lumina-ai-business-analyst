"""Bounded independent sales reads. Never infer a filter from a sibling task."""
import re
from concurrent.futures import ThreadPoolExecutor

from agents.intent import FILE, METRIC, direct, task_clauses
from database.region_scope import REGION
from database.sales_query import CALENDAR_PERIOD, compile_sales
from graph.conditions import needs_hitl
from graph.state import new_state
from tools import turn
from tools.catalog import _REGISTRY

_MEASURE = r"(?:revenue|sales|units(?: sold)?|quantity|orders|order count)"
_SCOPE = rf"(?: (?:in|for) {REGION})?(?: (?:in|for) (?:{CALENDAR_PERIOD}|(?:last|this) (?:month|year|quarter)))?"
_ENGLISH = re.compile(
    rf"(?:please )?(?:(?:(?:show|find|give me) (?:total )?{_MEASURE}|count orders)"
    rf"(?: by (?:region|month|category|year))?|show top (?:[1-9]|10) products by revenue){_SCOPE}", re.I)
_HINDI = re.compile(
    rf"(?:({REGION}) (?:ki|ke|ka) )?(?:(sales|revenue|units) (?:dikhao|batao)|orders count karo)", re.I)
_SIGNAL = re.compile(METRIC + r"|\b(?:units|quantity|volume)\b", re.I)


def _canonical(part):
    if match := _HINDI.fullmatch(part):
        scope = " in " + match[1].title() if match[1] else ""
        return ("Show " + match[2] if match[2] else "Count orders") + scope
    if _ENGLISH.fullmatch(part):
        return part
    raise ValueError


def prepare(state):
    if not state.get("document_owner") or state.get("named_document") or state.get("pending_pdf"):
        return False
    text = " ".join(state["question"].split()).rstrip("?.!")
    parts = [p.rstrip(",") for p in task_clauses(text)]
    if len(parts) < 2 or re.search(FILE, text, re.I) or not _SIGNAL.search(parts[0]):
        return False
    # Avoid treating dependent requests as a second unrestricted database read.
    if not all(_SIGNAL.search(p) for p in parts) and not any(
            re.search(r"\b(?:its|their|uske|uski|there|that region|same period)\b", p, re.I)
            for p in parts[1:]):
        return False
    try:
        if len(parts) > 3:
            raise ValueError
        tasks = [_canonical(p) for p in parts]
        plans = [compile_sales(q) for q in tasks]
        if len({p.sql for p in plans}) != len(tasks):
            raise ValueError
    except ValueError:
        direct(state, "clarify", "Ask for two or three distinct sales metrics or scopes. "
               "Name each filter explicitly, for example 'Show sales in East and count orders in West'.")
        state["tool_plan"] = turn.plan(state)
        return True
    if turn.SALES not in _REGISTRY.enabled(state["document_owner"]):
        direct(state, "clarify", "Sales access is required for these tasks.")
        state.update(verification="unavailable", tool_plan=turn.plan(state))
        return True
    parallel = state.get("parallel") and not re.search(r"\b(?:then|phir)\b", text, re.I)
    state.update(route="sales_tasks", sales_tasks=tasks,
                 route_reason="Each sales question has its own scope.",
                 tool_plan=dict(steps=[p.metric for p in plans], tools=[turn.SALES] * len(tasks),
                                mode="parallel" if parallel else "sequential", selection_score=1.0))
    return True


def _run(engine, owner, question):
    child = new_state(question)
    child.update(route="sql_only", document_owner=owner, execution_trace=[],
                 retry_limit=1, tool_plan={"tools": [turn.SALES]})
    if needs_hitl(child) or turn.suspicious(question):
        child["verification"] = "blocked"
    else:
        child = engine.source(child, turn.SALES)
        if child["route"] != "clarify":
            child = engine._step(child, "verify", engine.check)
    status = child.get("verification", "unavailable")
    if status == "evidence_checked" and not child.get("sales_metric"):
        status = "failed"
    checked = status == "evidence_checked"
    result = dict(question=question, verification=status,
                  analysis=child["analysis"] if checked else "Unable to verify this task.",
                  results=child["results"] if checked else [], sql=child["sql"] if checked else "")
    return result, child["execution_trace"], child["retries"]


def execute(engine, state):
    tasks = state.pop("sales_tasks")

    def run(question):
        return _run(engine, state["document_owner"], question)

    if state["tool_plan"]["mode"] == "parallel":
        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            completed = list(pool.map(run, tasks))
    else:
        completed = [run(q) for q in tasks]
    answers = []
    for number, (answer, trace, retries) in enumerate(completed, 1):
        state["execution_trace"].extend(dict(item, task=number) for item in trace)
        state["retries"] += retries
        answers.append(answer)
    passed = sum(a["verification"] == "evidence_checked" for a in answers)
    status = "evidence_checked" if passed == len(tasks) else "partial" if passed else "unavailable"
    summary = "\n\n".join(f"**{i}. {a['question']}**\n\n{a['analysis']}" for i, a in enumerate(answers, 1))
    state.update(route="sql_only", answer_type="data_analysis", task_results=answers,
                 analysis=summary, verification=status, sql_valid=bool(passed))
    return state
