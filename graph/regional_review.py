"""A bounded region ranking -> like-for-like comparison -> optional PDF lookup."""
import re

from agents.intent import direct
from database.region_scope import REGIONS
from graph.conditions import needs_hitl
from graph.state import new_state
from rag.scoped import owned
from tools import turn


_REQUEST = re.compile(
    r"(?:please )?(?:find|show|identify|get) (?:me )?(?:the )?"
    r"(?:(?:highest|top)[ -]revenue region|(?:top|highest) region by revenue|"
    r"region with (?:the )?highest revenue)"
    r"(?:,? (?:and |then |and then )?)compare (?:it|its revenue|that region) "
    r"(?:with|to|against) (?:last year|the previous year)"
    r"(?:,? (?:and |then |and then )?(?:check|find|look up) (?:its|the) (?:revenue )?target "
    r"(?:from|in) (?:the |my )?(?P<file>(?:uploaded )?pdf|[\w .-]+\.pdf))?[?.!]?", re.I)


def prepare(state):
    request = _REQUEST.fullmatch(" ".join(state["question"].split()))
    if not state.get("document_owner"):
        return False
    if not request:
        # Never let an unsupported modifier collapse a dependent request to a
        # single database read (for example, ranking a specified year).
        if (re.search(r"\b(?:highest|top)\b", state["question"], re.I)
                and re.search(r"\bregion\b", state["question"], re.I)
                and re.search(r"\bcompare (?:it|its revenue|that region)\b", state["question"], re.I)):
            direct(state, "clarify", "I can rank regions over all recorded dates and compare the leader "
                   "year to date. Try 'Show the top region by revenue and compare it to last year'.")
            state["tool_plan"] = turn.plan(state)
            return True
        return False
    name = request["file"]
    selected = None
    if name:
        docs = [d for d in owned(state["document_owner"]) if d["indexed"]
                and d["filename"].lower().endswith(".pdf")]
        if name.lower().endswith(".pdf"):
            docs = [d for d in docs if d["filename"].casefold() == name.casefold()]
        if len(docs) > 1:
            direct(state, "clarify", "Which PDF should I use for the target? Include its filename.")
            state["tool_plan"] = turn.plan(state)
            return True
        selected = docs[0] if docs else None
    steps = ["rank_regions", "compare_year_to_date"]
    tools = [turn.SALES, turn.SALES]
    if selected:
        steps.append("lookup_region_target")
        tools.append(turn.DOCS)
    state.update(route="regional_review", plan=steps, parallel=False,
                 route_reason="Compare the verified revenue leader with the same period last year.",
                 tool_plan=dict(mode="sequential", tools=tools, selection_score=1.0),
                 target_requested=bool(name),
                 target_pdf=(selected["id"], selected["filename"]) if selected else None)
    return True


def _read(engine, parent, question, tool):
    child = new_state(question)
    child.update(route="sql_only" if tool == turn.SALES else "rag_only",
                 document_owner=parent["document_owner"], execution_trace=[],
                 tool_plan={"tools": [tool]})
    if needs_hitl(child) or turn.suspicious(question):
        child.update(verification="blocked")
        return child
    child = engine.source(child, tool)
    if child["route"] != "clarify":
        child = engine._step(child, "verify", engine.check)
    parent["execution_trace"].extend(child["execution_trace"])
    parent["retries"] += child["retries"]
    return child


def _target(citations, doc_id, area):
    # Require a region-labelled value on its own line. Never infer attainment
    # from a value whose currency and accounting period may differ from sales.
    pattern = re.compile(
        rf"{area}(?: region)?(?: revenue| sales)? target(?: is| of)?\s*[:=-]?\s*"
        r"(?:(?:INR|USD|EUR|Rs\.?|[₹$€])\s*)?\d[\d,]*(?:\.\d+)?"
        r"(?: (?:million|billion|lakh|crore))?\.?", re.I)
    matches = {}
    for hit in citations:
        if hit["doc_id"] != doc_id or hit.get("ocr"):
            continue
        for line in hit["chunk"].splitlines():
            if pattern.fullmatch(line.strip()):
                matches[line.strip()] = hit
    return next(iter(matches.items())) if len(matches) == 1 else None


def execute(engine, state):
    state.update(route="sql_only", answer_type="data_analysis", grounded=False, citations=[])
    ranking = _read(engine, state, "Show total revenue by region", turn.SALES)
    if ranking.get("verification") != "evidence_checked" or ranking.get("sales_metric", {}).get("capped"):
        state.update(verification="unavailable", analysis="I could not verify the complete regional ranking.")
        return state
    rows = ranking["results"]
    if not rows:
        state.update(verification="no_evidence", analysis="No recorded regional revenue was found.")
        return state
    best = max(row["total_revenue"] for row in rows)
    leaders = [row["region"] for row in rows if row["total_revenue"] == best]
    if len(leaders) != 1 or leaders[0] not in REGIONS:
        return direct(state, "clarify", "No unique supported leader. Which region should I compare?")
    area = leaders[0]
    header = f"**Highest revenue across all recorded dates** — {area} ({best:,.2f})"
    comparison = _read(engine, state, f"Compare year-to-date revenue in {area} with last year", turn.SALES)
    if comparison.get("verification") != "evidence_checked":
        state.update(verification="partial", analysis=header + "\n\nThe comparison could not be verified.")
        return state
    state.update(columns=comparison.get("columns", []), results=comparison["results"], sql=comparison["sql"], sql_valid=True,
                 analysis=header + "\n\n" + comparison["analysis"],
                 verification="evidence_checked" if len(comparison["results"]) == 2 else "partial")
    if not state["target_requested"]:
        return state
    state.update(route="both", answer_type="hybrid_analysis")
    pdf = state["target_pdf"]
    match = None
    if pdf:
        doc_id, name = pdf
        doc = _read(engine, state, f"{area} target in {name}", turn.DOCS)
        if doc.get("verification") == "evidence_checked":
            match = _target(doc["citations"], doc_id, area)
    if match:
        line, hit = match
        state.update(grounded=True, citations=[hit],
                     rag_answer=f"**Target passage** — {line} [{hit['source']}, p. {hit['page']}]")
    else:
        state["verification"] = "partial"
        state["rag_answer"] = (f"No unambiguous target for {area} was verified in the retrieved passages."
                               if pdf else "Upload or name an indexed PDF to check the target.")
    state["analysis"] += "\n\n" + state["rag_answer"]
    return state
