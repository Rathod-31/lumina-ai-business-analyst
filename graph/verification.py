"""Reconstruct supported answers from returned rows and current authorized passages."""
import re

from datetime import date

from agents.intent import REGIONAL_BUDGET
from database.sales_query import describe
from graph.sales_evidence import check_sales
from rag import scoped, evidence


def check_documents(state):
    if state.get("document_unavailable"):
        state.update(grounded=False, rag_answer="Document search unavailable.")
        return
    if state.get("retrieval_failed"):
        raise ValueError("Document search unavailable")
    hits = state.get("citations") or []
    owner = state.get("document_owner")
    if owner is None:
        return  # Dependency-injected pipelines have no account registry.
    question = state.get("document_question", state["question"])
    docs, named = scoped.select_documents(scoped.owned(owner), question)
    allowed = {d["id"] for d in docs}
    if not hits:
        state.update(grounded=False, rag_answer="No matching passage found in the selected documents.")
        return
    with scoped.db._get_connection() as conn:
        if any(h.get("doc_id") not in allowed or not evidence.verified(conn, owner, h) for h in hits):
            raise ValueError("Unverified citation")
    for d in named:
        question = re.sub(re.escape(d["filename"]), " ", question, flags=re.I)
    words = set(re.findall(r"\w+", question.lower()))
    compare = len(named) > 1 or bool(words.intersection(("both", "compare", "comparison", "versus", "vs")))
    result = scoped.render(hits, docs, compare, "budget" in words)
    state.update(rag_answer=result["answer"], grounded=result["grounded"])


def regional_budget(state, rows, filename):
    """Pair only a single, explicitly labeled passage with a verified sales row."""
    hits = state.get("citations") or []
    if not state.get("grounded") or not rows or not state.get("sales_metric"):
        return ""
    if len(hits) == 1 and not hits[0].get("ocr") and hits[0]["source"].casefold() == filename.casefold():
        match = re.fullmatch(
            r"(North|South|East|West|Central) budget\s*(?:is|:|=)?\s*"
            r"(INR|USD|EUR|GBP|₹)\s*(\d{1,14}(?:\.\d{1,2})?)\.?",
            hits[0]["chunk"].strip(), re.I)
        if match:
            region = match[1].title()
            values = [r["total_revenue"] for r in rows if r.get("region") == region]
            if len(values) == 1 and values[0] is not None:
                return (f"{region} revenue {values[0]:,.2f} across all recorded dates. "
                        f"{region} budget {match[2].upper()} {match[3]} [1]. "
                        "No variance calculated. The sales currency and budget period are unspecified.")
    state["verification"] = "partial"
    return ("Cannot match a single verified budget to a sales region. "
            "Check the region, amount and currency in the document.")


def verify(state):
    route = state["route"]
    rows = state.get("results", [])
    answer = state.get("analysis", "")
    expected = None
    if route in ("both", "rag_only"):
        check_documents(state)
        if route == "rag_only":
            expected = state.get("rag_answer", answer)
    if route != "rag_only":
        if state.get("sql_error") or not state.get("sql_valid"):
            state.update(results=[], columns=[], verification="partial" if route == "both" else "unavailable")
            expected = "I could not verify the database result. Please check the metric and filters."
        elif state.get("sales_metric"):
            info = state["sales_metric"]
            check_sales(state, rows, date.today())
            expected = describe(rows, info)
        else:
            state["verification"] = "query_only"
            expected = f"Query returned {len(rows)} rows. See the result table." if rows else "No matching data."
        if route == "analytics_focus":
            expected = ("No predictive model was run in chat. Use the dedicated analytics endpoint. "
                        "Any values below are historical.\n\n" + expected)
        if route == "both":
            expected += "\n\n**From your documents**\n\n" + (state.get("rag_answer") or "No matching evidence.")
            if re.search(r"\b(why|cause|caused|kyu|reasons?|drivers?)\b", state["question"], re.I):
                expected += "\n\nA total alone cannot establish a change or its cause."
    if route in ("both", "rag_only") and not state.get("grounded"):
        state["verification"] = "partial" if rows or state.get("citations") else "no_evidence"
    if state.get("document_unavailable") and state.get("sql_error"):
        state["verification"] = "unavailable"
    if expected != answer:
        state.update(analysis=expected, corrected=True, insights=[])
    if route == "both" and state.get("document_owner"):
        comparison = REGIONAL_BUDGET.fullmatch(state["question"].strip())
        if comparison and state.get("document_question") == f"budget in {comparison['file']}":
            summary = regional_budget(state, rows, comparison["file"])
            if summary:
                state["analysis"] += "\n\n" + summary
    state.setdefault("verification", "evidence_checked")
    return state
