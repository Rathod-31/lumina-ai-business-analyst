"""Plan verified regional reads from a bounded set of operations."""
import re
import sqlite3
import time
from datetime import date

from database.sales_query import CALENDAR_PERIOD, period

from agents.intent import direct
from database.region_scope import REGIONS
from graph.conditions import needs_hitl
from graph.state import new_state
from memory.turns import ACTIVE
from rag.scoped import owned
from tools.catalog import _REGISTRY
from tools import turn


_RANK = re.compile(
    r"(?:find|show|identify|get) (?:me )?(?:the )?"
    r"(?:(?:highest|lowest|top|bottom)[ -]revenue region|"
    r"(?:top|bottom|highest|lowest) region by revenue|"
    r"region with (?:the )?(?:highest|lowest) revenue)", re.I)
_PERIOD = r"(?:with|to|against) (?:last year|the previous year)"
_NAMED = re.compile(r"compare (?:revenue in (\w+)|(\w+) revenue) " + _PERIOD, re.I)
_COMPARE = re.compile(r"compare (?:it|its revenue|that region) " + _PERIOD, re.I)
_PRODUCTS = re.compile(r"(?:show|find|list|get) (?:its|the) top ([1-9]|10) products(?: by revenue)?", re.I)
_ORDERS = re.compile(r"(?:count its orders|show its order count)", re.I)
_UNITS = re.compile(r"show its (?:total )?units(?: sold)?", re.I)
_TARGET = re.compile(r"(?:check|find|look up) (?:its|the) (?:revenue )?target "
                     r"(?:from|in) (?:the |my )?((?:uploaded )?pdf|[\w .-]+\.pdf)", re.I)
_LINK = re.compile(r"(?:,? (?:and then |then |and )?|; )(?=compare |count its |show |find |list |get |check |look up )", re.I)
_DATES = re.compile(rf" (?:in|for) ({CALENDAR_PERIOD})$", re.I)
_OMIT = re.compile(r" (?:without|excluding|leaving out) (\w+)(?: and (\w+))?$", re.I)
_HINDI = re.compile(
    r"(\w+)(?: aur (\w+))? ko hata ?kar sabse (zyada|kam) revenue wala region "
    r"aur uske top ([1-9]|10) products dikhao", re.I)
_RANK_STEP = "rank_regions"
_COMPARE_STEP = "compare_year_to_date"
_PRODUCT_STEP = "rank_products"
_TARGET_STEP = "lookup_region_target"
_ORDER_STEP = "count_orders"
_UNIT_STEP = "sum_units"


def _parse(question):
    """Return an ordered list of approved operations, never user-provided tool names."""
    text = re.sub(r"^please ", "", " ".join(question.split()), flags=re.I)
    text = text.rstrip("?.!")
    if match := _HINDI.fullmatch(text):
        direction = "highest" if match[3].lower() == "zyada" else "lowest"
        names = " and ".join(name for name in match.group(1, 2) if name)
        text = (f"Find the {direction} revenue region without {names} "
                f"and show its top {match[4]} products")
    parts = _LINK.split(text)
    if not 2 <= len(parts) <= 4:
        return None
    region = file = limit = None
    window = None
    if dates := _DATES.search(parts[0]):
        window = dates[1]
        parts[0] = parts[0][:dates.start()]
    excluded = []
    if omit := _OMIT.search(parts[0]):
        excluded = [name.title() for name in omit.groups() if name]
        if len(set(excluded)) != len(excluded) or not set(excluded).issubset(REGIONS):
            return None
        parts[0] = parts[0][:omit.start()]
        if not window and (dates := _DATES.search(parts[0])):
            window = dates[1]
            parts[0] = parts[0][:dates.start()]
        if not _RANK.fullmatch(parts[0]):
            return None
    named = _NAMED.fullmatch(parts[0])
    if named and not window:
        region = (named[1] or named[2]).title()
        if region not in REGIONS:
            return None
        steps = [_COMPARE_STEP]
    elif _RANK.fullmatch(parts[0]):
        steps = [_RANK_STEP]
    else:
        return None
    for clause in parts[1:]:
        if _COMPARE.fullmatch(clause):
            step = _COMPARE_STEP
        elif _RANK_STEP in steps and _ORDERS.fullmatch(clause):
            step = _ORDER_STEP
        elif _RANK_STEP in steps and _UNITS.fullmatch(clause):
            step = _UNIT_STEP
        elif products := _PRODUCTS.fullmatch(clause):
            step, limit = _PRODUCT_STEP, int(products[1])
        elif target := _TARGET.fullmatch(clause):
            step, file = _TARGET_STEP, target[1]
        else:
            return None
        if step in steps:
            return None
        steps.append(step)
    # Keep document content outside the SQL chain, even when requested first.
    if file:
        steps.remove(_TARGET_STEP)
        steps.append(_TARGET_STEP)
    return steps, region, bool(re.search(r"\b(lowest|bottom)\b", parts[0], re.I)), limit, file, excluded, window


def continue_pdf(state, previous):
    """Accept a filename only for an active, account-scoped pending review."""
    if not previous or not state.get("document_owner"):
        return False
    pending = previous.get("pending_pdf")
    if not pending or not 0 <= time.time() - pending["started"] <= ACTIVE:
        return False
    reply = re.fullmatch(r"(?:use )?([\w .-]{1,251}\.pdf)[.!]?", state["question"].strip(), re.I)
    if not reply:
        return False
    state.update(context_used=True, pdf_reply=reply[1], pending_pdf=pending)
    return True


def _pending(state, area=None):
    prior = state.get("resume_pdf") or {}
    state["pending_pdf"] = dict(started=prior.get("started", state["context_time"]),
                                request=prior.get("request", state["question"]), area=area)


def prepare(state):
    if not state.get("document_owner"):
        return False
    q = " ".join(state["question"].split())
    pending = state.get("pending_pdf")
    request = _parse(pending["request"] if pending else q)
    if not request:
        ranked = re.search(r"\b(?:highest|top|lowest|bottom)\b", q, re.I) and re.search(r"\bregion\b", q, re.I)
        named = re.match(r"(?:please )?compare .*revenue.*(?:last|previous) year", q, re.I)
        # Only inspect follow-up actions. "Top 3 products per region" is
        # an ordinary grouped query, not a request to select a region first.
        followups = _LINK.split(re.sub(r"^please ", "", q, flags=re.I))[1:]
        dependent = re.search(r"\b(?:compare (?:it|its revenue|that region)|(?:its|the) (?:revenue )?target|"
                              r"its (?:orders?|(?:total )?units)|(?:its|the) top (?:\d+ )?products)\b", " ".join(followups), re.I)
        hindi_followup = re.search(r"\bregion aur uske top\b", q, re.I)
        if ((ranked or named) and dependent) or hindi_followup:
            direct(state, "clarify", "Choose one region or rank by revenue for one year, quarter or month. "
                   "Try “Find the top region by revenue in Q2 2025 and show its top 3 products”.")
            state["tool_plan"] = turn.plan(state)
            return True
        return False
    steps, area, lowest, limit, name, excluded, window = request
    today = date.today()
    if window and _COMPARE_STEP in steps and period(window.lower(), today)[1] > today:
        direct(state, "clarify", "Choose a completed year, quarter or month for comparison with last year.")
        state["tool_plan"] = turn.plan(state)
        return True
    if pending:
        name = state["pdf_reply"]
        if pending["area"]:
            if (pending["area"] not in REGIONS or
                    turn.SALES not in _REGISTRY.enabled(state["document_owner"])):
                direct(state, "clarify", "Sales access is required to continue this review.")
                state.update(verification="unavailable", tool_plan=turn.plan(state))
                return True
            area = pending["area"]
            steps = [_TARGET_STEP]
    selected = None
    if name:
        docs = [d for d in owned(state["document_owner"]) if d["indexed"]
                and d["filename"].lower().endswith(".pdf")]
        if name.lower().endswith(".pdf"):
            docs = [d for d in docs if d["filename"].casefold() == name.casefold()]
        if len(docs) > 1 or (pending and not docs):
            if not pending:
                _pending(state)
            prompt = ("Which PDF should I use for the target?" if docs
                      else "I could not find that indexed PDF.")
            direct(state, "clarify", prompt + " Reply with the exact filename, for example 'Use goals.pdf'.")
            state["tool_plan"] = turn.plan(state)
            return True
        selected = docs[0] if docs else None
    state["resume_pdf"] = state.pop("pending_pdf", None)
    tools = [turn.DOCS if step == _TARGET_STEP else turn.SALES for step in steps
             if step != _TARGET_STEP or selected]
    # Independent follow-ups only need the verified region. Keep execution
    # ordered so the shared retry budget and evidence checks stay deterministic.
    original = pending["request"] if pending else q
    independent = (state.get("parallel") and steps[0] == _RANK_STEP
                   and not re.search(r"\b(?:then|phir)\b", original, re.I))
    dependencies = {step: ([] if i == 0 else [steps[0] if independent else steps[i - 1]])
                    for i, step in enumerate(steps)}
    state.update(route="regional_review", plan=steps, parallel=False,
                 route_reason="Use the named or verified region for each requested read.",
                 tool_plan=dict(mode="sequential", steps=steps, tools=tools, selection_score=1.0,
                                depends_on=dependencies),
                 review_area=area, review_period=window, excluded_regions=excluded, lowest=lowest, product_limit=limit,
                 target_pdf=(selected["id"], selected["filename"]) if selected else None)
    return True


def _read(engine, parent, question, tool, operation):
    metric = parent["tool_plan"]["read_metrics"][operation]
    child = new_state(question)
    child.update(route="sql_only" if tool == turn.SALES else "rag_only",
                 document_owner=parent["document_owner"], execution_trace=[],
                 retry_limit=max(0, 2 - parent["retries"]),
                 tool_plan={"tools": [tool]})
    if needs_hitl(child) or turn.suspicious(question):
        metric["reason"] = "blocked"
        child.update(verification="blocked")
        return child
    started = time.perf_counter()
    child = engine.source(child, tool)
    if child["route"] != "clarify":
        child = engine._step(child, "verify", engine.check)
    metric.update(duration_ms=round((time.perf_counter() - started) * 1000, 2),
                  retries=child["retries"])
    trace = child["execution_trace"]
    if any(item["status"] == "denied" for item in trace):
        metric["reason"] = "access_denied"
    elif child.get("retryable"):
        metric["reason"] = "transient_failure"
    elif child.get("verification") == "failed":
        metric["reason"] = "verification_failed"
    elif child.get("verification") == "unavailable" or child.get("retrieval_failed"):
        metric["reason"] = "read_unavailable"
    parent["execution_trace"].extend(dict(item, operation=operation) for item in trace)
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


def _can_resume(state, result, next_step):
    """Only a transient read failure may leave an independent step runnable."""
    if not result.get("retryable") or result.get("verification") != "unavailable":
        return False
    plan = state["tool_plan"]
    if any(plan["outcomes"][step] != "verified" for step in plan["depends_on"][next_step]):
        return False
    return _sales_allowed(state, next_step)


def _sales_allowed(state, step):
    try:
        if turn.SALES in _REGISTRY.enabled(state["document_owner"]):
            return True
        reason = "access_denied"
    except sqlite3.Error:
        reason = "access_unavailable"
    plan = state["tool_plan"]
    if step:
        plan["read_metrics"][step]["reason"] = reason
    for operation, status in plan["outcomes"].items():
        if status == "verified":
            plan["outcomes"][operation] = "withheld"
            plan["read_metrics"][operation]["reason"] = reason
    # Revoke the whole derived answer, including any pending PDF continuation.
    state.update(verification="unavailable", analysis="Sales access could not be confirmed.",
                 results=[], columns=[], sql="", sql_valid=False, grounded=False,
                 citations=[], rag_answer="", pending_pdf=None)
    return False


def execute(engine, state):
    state.update(route="sql_only", answer_type="data_analysis", grounded=False, citations=[])
    outcomes = dict.fromkeys(state["plan"], "skipped")
    metrics = {step: dict(duration_ms=None, retries=0, reason=None) for step in outcomes}
    state["tool_plan"] = dict(state["tool_plan"], outcomes=outcomes, read_metrics=metrics)
    _execute(engine, state, outcomes)
    if state.get("verification") in {"partial", "evidence_checked"}:
        _sales_allowed(state, None)
    # Finalize after cross-read validation, including early returns and skipped steps.
    for step, status in outcomes.items():
        metric = metrics[step]
        if metric["reason"]:
            continue
        if status == "skipped":
            parents = state["tool_plan"]["depends_on"][step]
            failed = any(outcomes[parent] != "verified" for parent in parents)
            metric["reason"] = "dependency_failed" if failed else "workflow_stopped"
        elif step == _TARGET_STEP and not state["target_pdf"]:
            metric["reason"] = "missing_pdf"
        elif status in {"unavailable", "failed"}:
            metric["reason"] = "verification_failed"
        elif status == "clarify":
            metric["reason"] = "ambiguous_region"
        elif status == "partial":
            metric["reason"] = "incomplete_period"
        elif status == "no_evidence":
            metric["reason"] = "no_evidence"
    for step, status in outcomes.items():
        state["execution_trace"].append(_summary(step, status, metrics[step]))
    return state


def _summary(step, status, metric):
    """Use the existing audit panel's step, status and duration fields."""
    labels = {_RANK_STEP: "Region ranking", _COMPARE_STEP: "Revenue comparison",
              _PRODUCT_STEP: "Top products", _UNIT_STEP: "Units sold",
              _ORDER_STEP: "Order count", _TARGET_STEP: "PDF target"}
    parts = [status.replace("_", " ")]
    if metric["reason"]:
        parts.append(metric["reason"].replace("_", " "))
    retries = metric["retries"]
    if retries:
        parts.append(f"{retries} retry" if retries == 1 else f"{retries} retries")
    return dict(kind="regional_summary", operation=step, step=labels[step],
                status=" · ".join(parts), duration_ms=metric["duration_ms"])


def _execute(engine, state, outcomes):
    ranking = None
    counts = {}
    sections = {}
    area = state["review_area"]
    window = state["review_period"]
    suffix = f" in {window}" if window else ""
    for index, step in enumerate(state["plan"]):
        if step == _RANK_STEP:
            question = "Show total revenue by region" + suffix
            if state["excluded_regions"]:
                question += " without " + " and ".join(state["excluded_regions"])
            ranking = _read(engine, state, question, turn.SALES, step)
            area = _rank(state, ranking)
            if not area:
                outcomes[step] = "clarify" if state["route"] == "clarify" else state["verification"]
                return state
            outcomes[step] = "verified"
        elif step == _TARGET_STEP:
            if not _sales_allowed(state, step):
                return state
            _lookup(engine, state, area)
            outcomes[step] = ("verified" if state["grounded"] else
                              "no_evidence" if state.get("pending_pdf") else "unavailable")
            return state
        else:
            if step == _COMPARE_STEP and window:
                question = f"Compare revenue in {area} for {window} with last year"
                label = f"{window} compared with the same period last year"
            elif step == _COMPARE_STEP:
                question = f"Compare year-to-date revenue in {area} with last year"
                label = "Year-to-date comparison"
            elif step in (_ORDER_STEP, _UNIT_STEP):
                metric = "order count" if step == _ORDER_STEP else "total units sold"
                label = f"{metric.capitalize()} in {area}{suffix}"
                question = f"Show {metric} in {area}{suffix}"
            elif step == _PRODUCT_STEP:
                count = state["product_limit"]
                question = f"Show top {count} products by revenue in {area}{suffix}"
                label = f"Top {count} products by revenue in {area}{suffix}"
            else:
                raise ValueError("Unknown regional operation")
            result = _read(engine, state, question, turn.SALES, step)
            if window and step == _COMPARE_STEP and result.get("verification") == "evidence_checked":
                # A second read of the same period must agree with the original ranking.
                ranked = next(r["total_revenue"] for r in ranking["results"] if r["region"] == area)
                current = [r["total_revenue"] for r in result["results"] if r["year"] == window[-4:]]
                if current != [ranked]:
                    result["verification"] = "failed"
            if result.get("verification") != "evidence_checked":
                state["verification"] = "partial" if state["analysis"] else "unavailable"
                if result.get("retryable"):
                    if ranking and not state["results"]:
                        _table(state, ranking)
                    reason = "The database is temporarily unavailable. Please try again later."
                elif result.get("route") == "clarify":
                    reason = "Check your sales access or the requested filters."
                else:
                    reason = "The returned evidence failed validation."
                unavailable = result.get("retryable") or result.get("route") == "clarify"
                outcomes[step] = "unavailable" if unavailable else "failed"
                state["analysis"] += f"\n\n{label} could not be verified. {reason}"
                remaining = state["plan"][index + 1:]
                if not remaining:
                    return state
                if _can_resume(state, result, remaining[0]):
                    continue
                state["analysis"] += " Remaining steps skipped."
                return state
            # Orders count sales rows. A ranked region has at least one row,
            # and each row references only one product.
            if ranking and step in {_ORDER_STEP, _PRODUCT_STEP}:
                rows = result["results"]
                counts[step] = rows[0]["order_count"] if step == _ORDER_STEP else len(rows)
                if _ORDER_STEP in counts and counts[_ORDER_STEP] < max(1, counts.get(_PRODUCT_STEP, 0)):
                    for operation in counts:
                        outcomes[operation] = "failed"
                        state["tool_plan"]["read_metrics"][operation]["reason"] = "inconsistent_reads"
                        if operation in sections:
                            state["analysis"] = state["analysis"].replace(sections[operation], "", 1)
                    state.update(verification="partial", results=[], columns=[], sql="", sql_valid=False)
                    state["analysis"] += "\n\nThe sales counts conflict across reads. Repeat the review for fresh totals."
                    return state
            if step == _UNIT_STEP and result["results"] and result["results"][0]["total_units"] is None:
                outcomes[step] = "no_evidence"
                state["verification"] = "partial"
                state["analysis"] += f"\n\n{label} could not be verified. No matching sales records."
                continue
            if result["results"] or not state["results"]:
                _table(state, result)
            sections[step] = f"\n\n**{label}**\n\n" + result["analysis"]
            state["analysis"] += sections[step]
            outcomes[step] = "verified"
            if not result["results"] or (step == _COMPARE_STEP and len(result["results"]) != 2):
                outcomes[step] = "partial" if result["results"] else "no_evidence"
                state["verification"] = "partial"
    return state


def _table(state, result):
    state.update(columns=result.get("columns", []), results=result["results"],
                 sql=result["sql"], sql_valid=True)
    state.setdefault("verification", "evidence_checked")


def _rank(state, ranking):
    if ranking.get("verification") != "evidence_checked" or ranking.get("sales_metric", {}).get("capped"):
        state.update(verification="unavailable", analysis="I could not verify the complete regional ranking.")
        return None
    rows = ranking["results"]
    if not rows:
        state.update(verification="no_evidence", analysis="No recorded regional revenue was found.")
        return None
    excluded = state["excluded_regions"]
    names = [row["region"] for row in rows]
    if len(names) != len(set(names)) or not set(names).isdisjoint(excluded):
        state.update(verification="unavailable", analysis="I could not verify the regional scope.")
        return None
    choose = min if state["lowest"] else max
    best = choose(row["total_revenue"] for row in rows)
    leaders = [row["region"] for row in rows if row["total_revenue"] == best]
    if len(leaders) != 1 or leaders[0] not in REGIONS:
        direct(state, "clarify", "No unique supported region. Which region should I use?")
        return None
    area = leaders[0]
    direction = "Lowest" if state["lowest"] else "Highest"
    when = "in " + state["review_period"] if state["review_period"] else "across all recorded dates"
    scope = ", excluding " + " and ".join(excluded) if excluded else ""
    state["analysis"] = f"**{direction} revenue {when}{scope}** — {area} ({best:,.2f})"
    if not any(step in state["plan"] for step in (_COMPARE_STEP, _PRODUCT_STEP)):
        _table(state, ranking)
    return area


def _lookup(engine, state, area):
    lookup_only = state["plan"] == [_TARGET_STEP]
    if lookup_only:
        state.update(route="rag_only", answer_type="document_qa")
    else:
        state.update(route="both", answer_type="hybrid_analysis")
    pdf = state["target_pdf"]
    match = None
    if pdf:
        doc_id, name = pdf
        doc = _read(engine, state, f"{area} target in {name}", turn.DOCS, _TARGET_STEP)
        if doc.get("verification") == "evidence_checked":
            match = _target(doc["citations"], doc_id, area)
    if match:
        line, hit = match
        state.setdefault("verification", "evidence_checked")
        state.update(grounded=True, citations=[hit],
                     rag_answer=f"**Target passage** — {line} [{hit['source']}, p. {hit['page']}]")
    else:
        state["verification"] = "no_evidence" if lookup_only else "partial"
        if pdf and doc.get("verification") in {"failed", "blocked", "unavailable"}:
            state["rag_answer"] = "Document lookup could not be verified. Check access and try again."
        else:
            _pending(state, area)
            reason = (f"No unambiguous target for {area} was verified in the retrieved passages."
                      if pdf else "Upload or name an indexed PDF to check the target.")
            state["rag_answer"] = reason + " Reply with its filename, for example 'Use goals.pdf'."
    state["analysis"] = (state["analysis"] + "\n\n" + state["rag_answer"]).strip()
    return state
