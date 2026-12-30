"""Deterministic evidence checks. These are lexical diagnostics, not semantic judgments."""
import re
from decimal import Decimal

STOP = set("a an the to of is are was were do does did what how much many when where who which "
           "in on for from at by and or please show tell me about it our this that".split())
NEGATIVE = {"no", "not", "never", "without", "cannot", "none"}
OPPOSITES = ({"rose", "increased", "grew", "up", "increase"}, {"fell", "decreased", "declined", "down", "decrease"})
NUMBER = re.compile(r"(?<!\w)([+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(%|percent\b|thousand\b|million\b|billion\b|crore\b|lakh\b)?", re.I)


def terms(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - STOP


def numbers(text):
    return tuple((Decimal(n.replace(",", "").replace("−", "-")), "%" if unit == "percent" else unit)
                 for n, unit in NUMBER.findall(text.casefold()))


def clauses(text):
    return [s for s in re.split(r"[;!?\n]+|\.(?:\s+|$)", text) if terms(s)]


def coverage(expected, actual):
    return round(len(expected & actual) / len(expected), 4) if expected else None


def supported(claim, evidence):
    words, nums = claim
    for source, values in evidence:
        if nums and nums != values:
            continue
        if bool(words & NEGATIVE) != bool(source & NEGATIVE):
            continue
        up, down = OPPOSITES
        if (words & up and source & down) or (words & down and source & up):
            continue
        if nums and not words <= source:
            continue
        if coverage(words, source) >= .8:
            return True
    return False


def normalize(text):
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.replace("−", "-")).casefold()


def features(text):
    return [(terms(s), numbers(s)) for s in clauses(normalize(text))]


def score(question, answer, context=None, source_data=None, reference=None,
          retrieved_ids=None, relevant_ids=None):
    if not question.strip() or not answer.strip():
        raise ValueError("Question and answer are required")
    body = context or ""
    if source_data is not None:
        rows = source_data if isinstance(source_data, list) else [source_data]
        if len(rows) > 500:
            raise ValueError("Limit source rows to 500")
        for row in rows:
            if isinstance(row, dict):
                if any(isinstance(v, (list, dict)) for v in row.values()):
                    raise ValueError("Use flat source rows")
                row = " ".join(f"{k} {v}" for k, v in row.items() if v is not None)
            if not isinstance(row, (str, int, float)):
                raise ValueError("Use text or flat source rows")
            body += "\n" + str(row)
            if len(body) > 50000:
                raise ValueError("Evidence exceeds 50000 characters")
    if len(body) > 50000:
        raise ValueError("Evidence exceeds 50000 characters")
    claims, evidence = features(answer), features(body)
    if len(claims) > 100 or len(evidence) > 500:
        raise ValueError("Limit the answer to 100 clauses and evidence to 500")
    if not claims:
        raise ValueError("Answer needs at least one checkable term")
    unsupported = [i for i, claim in enumerate(claims, 1)
                   if evidence and not supported(claim, evidence)]
    faith = round(1 - len(unsupported) / len(claims), 4) if evidence else None
    relevance = coverage(terms(normalize(question)), terms(normalize(answer)))
    targets = features(reference or "")
    if len(targets) > 100:
        raise ValueError("Limit the reference to 100 clauses")
    complete = round(sum(supported(t, claims) for t in targets) / len(targets), 4) if targets else None
    precision = recall = None
    if (retrieved_ids is None) != (relevant_ids is None):
        raise ValueError("Supply both retrieved_ids and relevant_ids")
    if relevant_ids is not None:
        if any(not i.strip() or len(i) > 256 for i in retrieved_ids + relevant_ids):
            raise ValueError("Source IDs must contain 1 to 256 characters")
        found, expected = set(retrieved_ids), set(relevant_ids)
        precision, recall = coverage(found, expected), coverage(expected, found)
    overall = None
    if None not in (faith, relevance, complete):
        overall = round((faith + relevance + complete) / 3, 4)
    return dict(method="lexical_v1", faithfulness=faith, relevance=relevance,
                completeness=complete, hallucination_detected=bool(unsupported) if evidence else None,
                unsupported_clauses=unsupported, context_precision=precision, context_recall=recall,
                overall_score=overall)
