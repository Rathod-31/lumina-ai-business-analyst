"""Intent decisions that need no business data or provider credentials."""
import re
import time
from functools import lru_cache

GLOSSARY = {
    "revenue": "Revenue is income from sales before subtracting expenses. Selling 10 units at ₹50 earns ₹500 in revenue.",
    "profit": "Profit is what remains after costs. Revenue of ₹500 minus costs of ₹350 leaves ₹150.",
    "gross profit": "Gross profit is revenue minus the direct cost of the goods or services sold. It excludes overhead and tax.",
    "net profit": "Net profit is what remains after all expenses, interest and taxes are deducted from revenue.",
    "gross margin": "Gross margin is (revenue minus cost of goods sold) divided by revenue, expressed as a percentage.",
    "churn": "Churn measures customers lost during a period relative to customers at its start.",
    "customer churn": "Customer churn is the percentage of starting customers lost during a period.",
    "sql": "SQL is a language for querying relational data. GROUP BY can summarize sales for each region.",
    "rag": "Retrieval-augmented generation retrieves relevant evidence before composing an answer.",
    "working capital": "Working capital equals current assets minus current liabilities. It measures short-term resources available to operate.",
    "cash flow": "Cash flow tracks money received and paid during a period. Positive net cash flow means inflows exceeded outflows.",
    "conversion rate": "Conversion rate is the percentage of eligible visitors or leads who complete a desired action.",
    "roi": "Return on investment is net gain divided by the investment cost, usually expressed as a percentage.",
    "kpi": "A key performance indicator measures progress toward a goal, such as monthly customer retention.",
    "forecasting": "Forecasting estimates future values from past observations and assumptions. Forecasts carry uncertainty.",
}
METRIC = r"\b(revenues?|bikri|turnover|sell|sold|buyers?|sales|orders?|units sold|deal size|customers?|profit|transactions?)\b"
FILE = r"\b(reports?|files?|documents?|pdfs?|uploaded|attachments?|attached|memos?|agreements?|briefings?|statements?|briefing note|roadmap|contract|policy|resume|docx|csv|txt)\b"
GROUP = r"(?:by|per) (region|product|customer|month)"
PROTOTYPES = {
    "sql_only": ("Calculate sales totals grouped by territory", "Count our buyers and purchases"),
    "rag_only": ("Find a clause in an attachment", "Quote the supplied briefing"),
    "analytics_focus": ("Estimate future demand", "Identify unusual fluctuations in business data"),
    "both": ("Contrast recorded sales with written targets", "Investigate causes using records and documents"),
}


# Keep label ownership explicit. Routes need not have equal numbers of examples.
EXAMPLES = tuple((route, text) for route, phrases in PROTOTYPES.items() for text in phrases) + (
    ("rag_only", "How much advance notice is needed to cancel?"),
    ("rag_only", "What is the cancellation notice period?"),
    ("rag_only", "How long is the warranty valid?"),
    ("rag_only", "What is the warranty end date?"),
    ("rag_only", "How many paid vacation days do employees get?"),
    ("rag_only", "What is the paid leave allowance?"),
    ("rag_only", "What are the refund eligibility rules?"),
    ("rag_only", "What is the returns and refund procedure?"),
    ("rag_only", "Warranty kitne din tak valid hai?"),
    ("analytics_focus", "Identify strange patterns in the data"),
    ("analytics_focus", "Look for irregular patterns in business metrics"),
    ("analytics_focus", "Check these figures for unusual patterns"),
    ("analytics_focus", "Spot irregularities in a series of numbers"),
    ("analytics_focus", "Estimate upcoming demand"),
    ("analytics_focus", "Detect unexpected deviations in the figures"),
)
MIN_SIMILARITY = 0.68
MIN_GAP = 0.10


def _normalized(batch, count):
    import numpy as np
    values = np.asarray(batch, dtype=float)
    if values.ndim != 2 or len(values) != count or not np.isfinite(values).all():
        raise ValueError("Invalid embedding batch")
    lengths = np.linalg.norm(values, axis=1, keepdims=True)
    if (lengths == 0).any() or not np.isfinite(lengths).all():
        raise ValueError("Invalid embedding lengths")
    return values / lengths


@lru_cache(maxsize=1)
def _examples(embedder, provider, model_name):
    # Only fixed public examples are cached, never questions or account data.
    return _normalized(embedder.embed_batch([p for _, p in EXAMPLES]), len(EXAMPLES))


def semantic_match(text, embedder):
    """Return (route, cosine, lead over next route) or abstain on weak evidence."""
    provider = getattr(embedder, "provider", None)
    if provider not in {"sentence-transformers", "transformers"}:
        return None
    try:
        if callable(getattr(embedder, "embed", None)):
            bank = _examples(embedder, provider, getattr(embedder, "model_name", None))
            query = _normalized([embedder.embed(text)], 1)[0]
        else:
            batch = embedder.embed_batch([text] + [p for _, p in EXAMPLES])
            vectors = _normalized(batch, len(EXAMPLES) + 1)
            query, bank = vectors[0], vectors[1:]
        scores = {}
        for (route, _), similarity in zip(EXAMPLES, bank @ query):
            scores[route] = max(scores.get(route, -1.0), float(similarity))
        first, second = sorted(scores, key=scores.get, reverse=True)[:2]
        score = scores[first]
        if score >= MIN_SIMILARITY:
            gap = score - scores[second]
            return (first if gap >= MIN_GAP else "clarify", min(score, 1.0), gap)
    except Exception:
        return None
    return None


def semantic_route(text, embedder):
    match = semantic_match(text, embedder)
    return match[0] if match and match[0] != "clarify" else None


def direct(state, route, answer):
    state.update(route=route, analysis=answer, answer_type="conversational" if route == "general"
                 else "clarification", plan=["planner"], route_reason="Conversation" if route == "general"
                 else "Missing or conflicting information", off_topic=False)
    return state


def conversational(q):
    if not q.endswith(" lumina"):
        q = re.sub(r"^(?:hey|hi|hello|namaste)[,!]? +", "", q)
    q = re.sub(r"^(explain|define) (?:the )?(?:term|concept of) ", r"\1 ", q)
    if re.fullmatch(r"(?:what|how) can you (?:help|assist)(?: me)?(?: with)?", q):
        q = "help"
    if re.fullmatch(r"(hi|hello|hey|good (morning|afternoon|evening)|namaste|how are you)( lumina)?", q):
        return "Hello! Ask me about your sales data, a business concept or an uploaded document."
    if re.fullmatch(r"(thank you|thanks|shukriya|dhanyavad|bye|goodbye)( so much| lumina)?", q):
        return "You're welcome. You can return to this conversation for another question."
    if q in {"help", "who are you", "what can you do", "how do i use this", "how can you help me",
             "tum kya kar sakte ho", "what is lumina"}:
        return "I can query sales data, find passages in files and compare both. Try 'Show revenue by region'."
    if re.fullmatch(r"(?:what is the )?difference between (?:revenue and profit|profit and revenue)", q):
        return "Revenue is the amount earned from sales. Profit is what remains after deducting expenses."
    for concept, answer in GLOSSARY.items():
        if re.fullmatch(r"(?:what is (?:a |the )?|define |explain |meaning of |what does |how do i calculate )" +
                        concept + r"(?: mean| in simple terms| in simple words)?", q) or q == concept + " kya hai":
            return answer
    return None


def context(state, previous):
    """Carry a bounded, explicit follow-up across one conversation only."""
    q = state["question"].strip().lower().rstrip("?.! ")
    previous = previous or {}
    if not 0 <= time.time() - previous.get("context_time", 0) <= 1800:
        previous = {}
    if q in {"summarize this conversation", "summarize this chat", "what did we discuss", "recap this chat"}:
        topics = previous.get("summary", [])
        state["context_used"] = bool(topics)
        return direct(state, "general", "Recent analysis topics in order — " + " → ".join(topics)
                      if topics else "No recent analysis topics in this conversation.")
    if re.fullmatch(r"(?:now )?(?:show |give me )?(?:only )?(?:the )?(?:highest|best|top)(?:[ -]performing)? region", q):
        if not previous.get("regional"):
            return direct(state, "clarify", "Which metric and period should I use to rank regions?")
        state.update(question="Top 1 region by total revenue", context_used=True)
        return
    if re.fullmatch(r"(?:now )?compare (?:it|that|this|that region|this region) (?:with|to|against) (?:last|previous) year", q):
        from memory.turns import REGIONS
        selected = previous.get("selected")
        if selected not in REGIONS:
            return direct(state, "clarify", "Which single region should I compare with last year?")
        state.update(question=f"Compare year-to-date revenue in {selected} with last year", context_used=True)
        return
    if re.fullmatch(r"(?:what (?:could be|is|was) the (?:reason|cause) (?:behind|for) (?:this|that|the) change|why did (?:this|it|that) (?:change|happen)|why)", q) and previous.get("compared"):
        state.update(context_used=True)
        return direct(state, "general", "The two revenue totals show a difference but cannot establish its cause. "
                      "Check order volume, average order value and product mix, or upload a report with evidence.")
    prior = previous.get("question", "")
    if re.match(r"^(select|with)\b", prior, re.I):
        prior = ""
    route = previous.get("route")
    q = re.sub(r"^(?:ab |now )?(region|product|customer|month)[ -]wise(?: dikhao)?$", r"by \1", q)
    group = re.fullmatch(r"(?:(?:and|now|same|what about|how about|show it|break it down) )?" + GROUP, q)
    region = re.fullmatch(r"(?:and|now|what about|how about|same for|only|for) (?:for )?(north|south|east|west|central)", q)
    rewritten = None
    if route == "clarify" and previous.get("pending_group") and re.fullmatch(r"(?:total )?(?:revenue|sales)", q):
        rewritten = f"{q} by {previous['pending_group']}"
    elif group or region:
        if previous.get("selected") or previous.get("compared"):
            return direct(state, "clarify", "Which region and time period should I keep for this breakdown?")
        if route != "sql_only" or not re.search(r"\b(revenue|sales)\b", prior, re.I):
            if group:
                state["pending_group"] = group[1]
            return direct(state, "clarify", "Which metric should I use, for example total revenue?")
        if group and re.search(r"\b(north|south|east|west|central)\b", prior, re.I) and group[1] != "region":
            return direct(state, "clarify", "Should I keep the region filter or use all regions?")
        if group:
            base = re.sub(r"\b" + GROUP + r"\b", "", prior, flags=re.I).rstrip(" ?.!")
            rewritten = f"{base} by {group[1]}"
        else:
            base = re.sub(r"\b(?:in |for )?(north|south|east|west|central)\b", "", prior, flags=re.I).rstrip(" ?.!")
            rewritten = f"{base} in {region[1]}"
    elif re.match(r"^(?:and |what about |how about |what is )?(?:its |that (?:file|document|report)\b|the same file\b)", q) or re.search(r"\b(?:in|from) (?:it|that file|the same document)$", q):
        sources = {c.get("source") for c in previous.get("citations", []) if c.get("source")}
        if len(sources) != 1 or route not in ("rag_only", "both"):
            return direct(state, "clarify", "Which file do you mean? Include the filename and the detail you need.")
        source = sources.pop()
        if not any(d["filename"] == source and d["id"] in {c.get("doc_id") for c in previous["citations"]}
                   for d in state.get("available_files", [])):
            return direct(state, "clarify", "That file is no longer available. Which document should I use?")
        rewritten = f"{state['question']} from {source}"
    if rewritten:
        state["question"] = " ".join(rewritten.split())
        state["context_used"] = True


# A field or policy lookup may omit the filename. Availability alone is not intent.
_DOCUMENT_FIELD = re.compile(
    r"\b(?:annual leave|paid (?:time off|leave|vacation)|vacation days?|leave (?:balance|entitlement)|"
    r"notice period|warranty|refund(?:s|ed|able)?|money back|cancellation (?:terms|deadline|fee)|"
    r"return window|reimbursement|invoice (?:number|date|amount)|payment terms|"
    r"(?:phone|mobile|contact) number|email address|project code|expiry date|renewal date)\b", re.I)
_UNSPECIFIED = re.compile(
    r"\b(?:numbers?|figures?|targets?|totals?|metrics?|budget|amounts?|deadlines?|"
    r"this value|the value|these results|that figure)\b", re.I)


def weak_intent(question):
    """Resolve missing-source cases after rules and local semantic matching."""
    if _DOCUMENT_FIELD.search(question):
        return "rag_only"
    if _UNSPECIFIED.search(question):
        return "clarify"
    return None


def early_decision(state, ask):
    q = " ".join(state["question"].lower().split()).rstrip("?.! ")
    answer = conversational(q)
    if answer:
        return direct(state, "general", answer)
    if re.fullmatch(r"(?:what about |and |how about |compare )?(?:the )?(?:other|previous|next|second|first) (?:one|ones|item|option)s?", q):
        return direct(state, "clarify", "Which item or file do you mean? Please name it.")
    if re.fullmatch(r"(?:(?:give|show) me |provide |do )?(?:a |the )?(?:breakdown|comparison|analysis|trend|details|numbers)", q):
        return direct(state, "clarify", "Which metric or file would you like to analyze?")
    if not q or re.fullmatch(r"(compare|compare them|tell me more|show me|analyze|analyse|what about|and|same|continue|more|why|explain|do it|show data|analyze this|show it|compare these|what about that|summarize it|show the trend|which is better|kya hua|aur batao)", q):
        return direct(state, "clarify", "Which metric or file should I analyze, and what should I compare?")
    if not re.search(FILE, q) and not state.get("named_document"):
        if re.match(r"^(what is|define|explain|how does|how do i calculate) ", q) and re.search(
                r"\b(margin|roi|churn|kpi|cash flow|break even|break-even|ebitda|retention|conversion rate|working capital|inflation|cagr|machine learning|sql|rag)\b", q
                ) and not re.search(r"\b(our|my|last|this|by|q[1-4]|20\d\d)\b", q):
            answer = ask("Explain this concept briefly. Do not claim access to company records. " + q)
            return direct(state, "general", answer or "I need an available language model to explain that concept.")
    return compound_decision(state)


_LINK = re.compile(r"\s+(?:and then|and|then|also|plus|aur|phir)\s+|;\s*", re.I)
_ACTION = re.compile(
    r"^(?:please )?(?:summarize|quote|read|extract|find|explain|check|search|list|show|"
    r"compare|give|tell|what|who|where|how many|count|calculate|forecast|predict)\b", re.I)
_HINDI_ACTION = re.compile(r"\b(?:dikhao|batao|nikalo|karo|dhundo)[.!? ]*$", re.I)
_DATA = re.compile(METRIC + r"|\b(?:quantity|units|volume)\b", re.I)


def task_clauses(question):
    """Keep lists and date ranges intact. A new request needs an action."""
    links = list(_LINK.finditer(question))
    start = 0
    for i, link in enumerate(links):
        end = links[i + 1].start() if i + 1 < len(links) else len(question)
        following = question[link.end():end].strip()
        preceding = question[start:link.start()].strip()
        if (_ACTION.match(following) or link.group().strip().lower() in {"then", "and then", "phir", ";"}
                or (_HINDI_ACTION.search(preceding) and _HINDI_ACTION.search(following))):
            yield preceding
            start = link.end()
    yield question[start:].strip()


# A single file supplies the budget. "Compare" refers to the two data sources.
REGIONAL_BUDGET = re.compile(
    r"(?:please )?compare (?:database|sql|recorded) (?:revenue|sales) by region "
    r"(?:with|against|to) (?:the )?budget (?:in|from) "
    r"(?P<file>[\w-][\w ().-]{0,178}\.(?:pdf|txt|docx|md|csv))[?.!]?", re.I)


def compound_decision(state):
    comparison = REGIONAL_BUDGET.fullmatch(state["question"].strip())
    if comparison and not re.search(r"\.(?:pdf|txt|docx|md|csv)\s", comparison["file"], re.I):
        state.update(sql_question="Show revenue by region",
                     document_question=f"budget in {comparison['file']}")
        return None
    parts = list(task_clauses(state["question"]))
    if len(parts) == 1:
        return None
    if len(parts) > 2 or not all(parts):
        return direct(state, "clarify", "Which single task should I start with?")
    files = [bool(re.search(FILE, part, re.I)) for part in parts]
    if sum(files) == 1:
        doc = parts[files.index(True)]
        data = parts[files.index(False)]
        # A reference back to the document does not authorize a database read.
        if not _DATA.search(data) or re.search(r"\b(its|their|therein|uska|uski|usme|from it)\b", data, re.I):
            return None
        if files[0] and re.match(r"^(?:quote|extract|read|summarize|explain)\b", data, re.I):
            return None
        if re.search(r"\b(forecast|predict|projected|anomalies)\b", data, re.I):
            return direct(state, "clarify", "Which should I do first, the forecast or the document search?")
        state.update(sql_question=data, document_question=doc)
    elif not any(files) and all(_DATA.search(part) for part in parts):
        return direct(state, "clarify", "There are two data tasks. Which one should I run first?")
    return None
