"""Reconstruct supported answers from returned rows and current authorized passages."""
import re

from database.sales_query import compile_sales, describe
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
    docs = scoped.owned(owner)
    named = [d for d in docs if scoped.mentions(question, d["filename"])]
    docs = named or docs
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
            plan = compile_sales(state.get("sql_question", state["question"]))
            if info["metric"] != plan.metric or info["dimensions"] != list(plan.dimensions) or info["scope"] != plan.scope:
                raise ValueError("Metric mismatch")
            if rows or plan.dimensions:
                plan.check(rows)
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
    state.setdefault("verification", "evidence_checked")
    return state
