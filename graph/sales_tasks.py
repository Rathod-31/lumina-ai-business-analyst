"""Bounded independent sales reads. Never infer a filter from a sibling task."""
import re
from concurrent.futures import ThreadPoolExecutor

from agents.intent import FILE, METRIC, direct, task_clauses
from database import read_budget
from database.region_scope import REGION
from database.sales_query import CALENDAR_PERIOD, compile_sales
from graph.conditions import needs_hitl
from graph.state import new_state
from graph.sales_evidence import check_task_scope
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


# Split inside the sales planner only. Document names, regional lists and
# date ranges belong to their existing parsers.
_BOUNDARY = re.compile(
    r"\s*[,;.!?&]+\s*(?:(?:and|then|aur|phir) )?|"
    r" (?:and then|and also|and|also|then|plus|aur|phir|as well as) ", re.I)
_AREA = re.compile(rf"\b{REGION}\b", re.I)
_PREFIX = re.compile(
    rf"(?:(?:please )?(?:show|find|give me|count|how many) )?({REGION}) "
    rf"(?:(?:ki|ke|ka) )?(?:total )?({_MEASURE})"
    rf"(?: (?:alag alag|bhi))?(?: (?:dikhao|batao|count karo))?", re.I)
_SUFFIX = re.compile(
    rf"(?:(?:how many|count) orders|{_MEASURE}) (?:in|for) {REGION}"
    rf"(?: (?:in|for) {CALENDAR_PERIOD})?", re.I)


def _parts(text):
    chunks = _BOUNDARY.split(text)
    if (len(chunks) > 1 and all(_SIGNAL.search(c) for c in chunks)
            and (any(_AREA.search(c) for c in chunks)
                 or all(re.match(r"(?:show|count|find|give me) ", c, re.I) for c in chunks))):
        # Preserve a single explicit two-measure request sharing one filter.
        if re.search(r"\b(?:both|dono)\b", text, re.I) and len(_AREA.findall(text)) <= 1:
            return [text]
        return chunks
    return [p.rstrip(",") for p in task_clauses(text)]


def _canonical(part):
    if match := _HINDI.fullmatch(part):
        scope = " in " + match[1].title() if match[1] else ""
        return ("Show " + match[2] if match[2] else "Count orders") + scope
    if match := _PREFIX.fullmatch(part):
        if re.search(r"\b(?:count|how many)\b", part, re.I) and match[2].lower() not in ("orders", "order count"):
            raise ValueError
        return f"Show {match[2]} in {match[1].title()}"
    if _SUFFIX.fullmatch(part):
        return "Show " + re.sub(r"^(?:how many|count) ", "", part, flags=re.I)
    if _ENGLISH.fullmatch(part):
        return part
    raise ValueError


def prepare(state):
    if not state.get("document_owner") or state.get("named_document") or state.get("pending_pdf"):
        return False
    text = " ".join(state["question"].split()).rstrip("?.!")
    parts = _parts(text)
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
        # An omitted verb can make a trailing filter apply to both metrics.
        # Only expand shorthand when every clause identifies its own region.
        if not all(_AREA.search(p) for p in parts) and any(
                not (_ENGLISH.fullmatch(p) or _HINDI.fullmatch(p)) for p in parts):
            raise ValueError
        tasks = [_canonical(p) for p in parts]
        plans = [compile_sales(q) for q in tasks]
        for part, plan in zip(parts, plans):
            check_task_scope(part, plan)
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
    if read_budget.expired():
        child["execution_trace"].append(dict(step="deadline", status="skipped", duration_ms=0))
    elif needs_hitl(child) or turn.suspicious(question):
        child["verification"] = "blocked"
    else:
        child = engine.source(child, turn.SALES)
        if child["route"] != "clarify":
            child = engine._step(child, "verify", engine.check)
    status = child.get("verification", "unavailable")
    if read_budget.expired():
        status = "timeout"
    elif status == "evidence_checked" and not child.get("sales_metric"):
        status = "failed"
    checked = status == "evidence_checked"
    failure = "Sales deadline reached." if status == "timeout" else "Unable to verify this task."
    result = dict(question=question, verification=status,
                  analysis=child["analysis"] if checked else failure,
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


def prepare_tool(state):
    """Reject unsupported compound calls before falling back to a single read."""
    question = state["question"]
    if re.search(FILE, question, re.I):
        raise ValueError("Use document search for file questions")
    if prepare(state):
        if state.get("verification") == "unavailable":
            raise PermissionError
        if state["route"] != "sales_tasks":
            raise ValueError("Unsupported sales tasks")
        return True
    # A dependent action after punctuation can lack a second sales keyword.
    clauses = _BOUNDARY.split(" ".join(question.split()).rstrip("?.!"))
    if len(list(task_clauses(question))) > 1 or any(
            re.match(r"(?:show|list|find|check|compare|get|count|how many|its|their|uske)\b",
                     clause, re.I) for clause in clauses[1:]):
        raise ValueError("Use chat for dependent requests")
    return False
