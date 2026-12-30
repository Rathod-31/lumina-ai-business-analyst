"""Owner-scoped retrieval of verbatim evidence, including offline operation."""
import io
import re
from pathlib import Path

from database import system_db as db
from rag.ingestion.parsers import DocumentParser
from rag import evidence
from rag.pages import read_pdf, passages, ScanError


def extract(content, filename, scanned=None):
    ext = Path(filename).suffix.lower()
    if ext not in DocumentParser.SUPPORTED_FORMATS:
        raise ValueError("Unsupported format")
    if ext == ".pdf":
        pages, ocr_pages = read_pdf(content)
        if scanned is not None:
            scanned.extend(ocr_pages)
    elif ext == ".docx":
        from docx import Document
        doc = Document(io.BytesIO(content))
        pages = ["\n".join([p.text for p in doc.paragraphs] +
                           [" ".join(c.text for c in row.cells)
                            for table in doc.tables for row in table.rows])]
    else:
        if b"\0" in content:
            raise ValueError("Binary content")
        pages = [content.decode("utf-8-sig")]
    chunks = []
    for number, page in enumerate(pages, 1):
        for part in passages(page):
            chunks.append((number, part))
            if len(chunks) > 5000:
                raise ValueError("Too many chunks")
    if not chunks:
        raise ValueError("No readable text")
    return chunks


def owned(user):
    return db.db_list_documents(user) if user else []


def mentions(question, name):
    return re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", question, re.I)


_STOP = set("""a all an and are as at be both by can compare could did do does document documents
explain file files find for from give have i in insights is it key list me mentioned my of on overview
or our pdf pdfs please provide report reports say says show summarize summary tell that the these
this to two uploaded us was were what when where which who why with would you according
hai kya ka ki ke mein batao""".split())


def rerank(hits, question, embedder):
    """Use a loaded local model only on owner-filtered lexical candidates."""
    hits.sort(key=lambda h: -h[0])
    if len(hits) < 2 or getattr(embedder, "provider", None) not in {
        "sentence-transformers", "transformers"
    }:
        return
    try:
        import numpy as np
        candidates = hits[:16]
        vectors = np.asarray(embedder.embed_batch([question] + [h[1]["chunk"] for h in candidates]))
        if vectors.ndim != 2 or len(vectors) != len(candidates) + 1 or not np.isfinite(vectors).all():
            return
        vectors = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)
        ranked = sorted(zip(candidates, vectors[1:] @ vectors[0]),
                        key=lambda pair: (pair[0][0], pair[1]), reverse=True)
        hits[:len(ranked)] = [item for item, _ in ranked]
    except Exception:
        # A model failure must not discard valid full-text matches.
        return


def select_documents(docs, question):
    """A dedicated budget lookup must not match a shorter filename suffix."""
    target = re.fullmatch(r"budget in ([\w-][\w ().-]*\.(?:pdf|txt|docx|md|csv))[?.!]?",
                          question.strip(), re.I)
    if target and not re.search(r"\.(?:pdf|txt|docx|md|csv)\s", target[1], re.I):
        exact = [d for d in docs if d["filename"].casefold() == target[1].casefold()]
        return exact, exact
    named = [d for d in docs if mentions(question, d["filename"])]
    return named or docs, named


def search(user, question, doc_id=None, embedder=None, encoder=None):
    docs = [d for d in owned(user) if doc_id is None or d["id"] == doc_id]
    docs, named = select_documents(docs, question)
    for d in named:
        question = re.sub(re.escape(d["filename"]), " ", question, flags=re.I)
    missing = {"answer": "No matching passage found in the selected documents.",
               "citations": [], "grounded": False, "confidence": None}
    if not docs or re.search(r"\b[\w-]+\.(pdf|txt|docx|md|csv|json|html?)\b", question, re.I):
        return missing
    terms = list(dict.fromkeys(re.findall(r"\w+", question.lower())))[:64]
    keywords = [t for t in terms if t not in _STOP]
    overview = any(t in terms for t in ("summarize", "summary", "insights", "summarise", "overview"))
    compare = len(named) > 1 or any(t in terms for t in ("both", "compare", "comparison", "versus", "vs"))
    overview = overview or (compare and not keywords)
    if not keywords and not overview:
        return missing
    if "phone" in keywords or "mobile" in keywords:
        keywords.extend(["phone", "mobile", "tel", "contact"])
    match = " OR ".join(f'"{t}"' for t in keywords)
    hits = []
    query = evidence.vectors(embedder, [question]) if match else []
    with db._get_connection() as conn:
        for doc in docs:
            hits.extend(evidence.candidates(conn, user, doc, match, query,
                                            evidence.model_key(embedder), overview))
    if not hits:
        return missing
    if encoder is None and not query:
        rerank(hits, question, embedder)
    ranked = evidence.rank(hits, question, encoder if match else None)
    first, extra, seen = [], [], set()
    with db._get_connection() as conn:
        for _, hit in ranked:
            if not evidence.verified(conn, user, hit):
                continue
            (extra if hit["doc_id"] in seen else first).append(hit)
            seen.add(hit["doc_id"])
    if not first:
        return missing
    citations = (first + extra)[:5]
    return render(citations, docs, compare, "budget" in terms)


def render(citations, docs, compare, budget):
    represented = {c["doc_id"] for c in citations}
    absent = [d["filename"] for d in docs if d["id"] not in represented] if compare else []
    parts = []
    if compare:
        if absent or len(represented) < 2:
            parts.append("Incomplete comparison. " + ("No verified excerpt shown for " + ", ".join(absent)
                         if absent else "At least two sources are needed."))
        else:
            delta = evidence.budget_difference(citations) if budget else ""
            parts.append(delta or "Matching passages by source")
    for i, hit in enumerate(citations, 1):
        label = " · OCR, verify numbers" if hit["ocr"] else ""
        parts.append(f"[{i}] {hit['source']} (p. {hit['page']}{label}) — {hit['chunk']}")
    return dict(answer="\n\n".join(parts), citations=citations, confidence=None,
                grounded=not compare or (not absent and len(represented) >= 2))
