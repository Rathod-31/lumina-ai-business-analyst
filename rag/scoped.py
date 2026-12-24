"""Owner-scoped retrieval of verbatim evidence, including offline operation."""
import io
import re
from pathlib import Path

from database import system_db as db
from rag.ingestion.parsers import DocumentParser


def extract(content, filename):
    ext = Path(filename).suffix.lower()
    if ext not in DocumentParser.SUPPORTED_FORMATS:
        raise ValueError("Unsupported format")
    if ext == ".pdf":
        from pypdf import PdfReader
        pages = (page.extract_text() or "" for page in PdfReader(io.BytesIO(content)).pages)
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
        page = page.strip()
        while page:
            end = len(page)
            if end > 900:
                end = max(page.rfind(" ", 650, 900), page.rfind("\n", 650, 900))
                if end < 0:
                    end = 900
            part = page[:end].strip()
            if re.search(r"\w", part):
                chunks.append((number, part))
            if len(chunks) > 5000:
                raise ValueError("Too many chunks")
            page = page[end:].strip()
    if not chunks:
        raise ValueError("No readable text")
    return chunks


def owned(user):
    return db.db_list_documents(user) if user else []


def mentions(question, name):
    return re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", question, re.I)


_STOP = set("""a all an and are as at be both by can compare could did do does document documents
explain file files find for from give have i in insights is it key list me mentioned my of on overview
or our pdf please provide report reports say says show summarize summary tell that the these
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


def search(user, question, doc_id=None, embedder=None):
    docs = [d for d in owned(user) if doc_id is None or d["id"] == doc_id]
    named = [d for d in docs if mentions(question, d["filename"])]
    if named:
        docs = named
        for d in named:
            question = re.sub(re.escape(d["filename"]), " ", question, flags=re.I)
    missing = {"answer": "No matching passage found in the selected documents.",
               "citations": [], "grounded": False, "confidence": None}
    if not docs or re.search(r"\b[\w-]+\.(pdf|txt|docx|md|csv|json|html?)\b", question, re.I):
        return missing
    terms = list(dict.fromkeys(re.findall(r"\w+", question.lower())))[:64]
    keywords = [t for t in terms if t not in _STOP]
    overview = any(t in terms for t in ("summarize", "summary", "insights", "summarise", "overview"))
    if not keywords and not overview:
        return missing
    if "phone" in keywords or "mobile" in keywords:
        keywords.extend(["phone", "mobile", "tel", "contact"])
    match = " OR ".join(f'"{t}"' for t in keywords)
    hits = []
    with db._get_connection() as conn:
        for d in docs:
            sql = """SELECT page, body, rowid FROM document_chunks
                     WHERE doc_id=? AND owner=?"""
            args = [d["id"], user]
            if match:
                sql += " AND document_chunks MATCH ? ORDER BY rank"
                args.append(match)
            else:
                sql += " ORDER BY rowid"
            for row in conn.execute(sql + " LIMIT 4", args):
                body = row["body"]
                words = set(re.findall(r"\w+", body.lower()))
                score = len(words.intersection(keywords))
                if keywords and score == 0:
                    continue
                hits.append((score, {"source": d["filename"], "doc_id": d["id"],
                                     "page": row["page"], "chunk": body}))
    if not hits:
        return missing
    rerank(hits, question, embedder)
    # Give distinct sources a place before repeating chunks from the same file.
    seen, first, rest = set(), [], []
    for score, hit in hits:
        if score < hits[0][0] / 2:
            continue
        (rest if hit["doc_id"] in seen else first).append(hit)
        seen.add(hit["doc_id"])
    citations = (first + rest)[:5]
    answer = "\n\n".join(f"[{i}] {c['source']} (p. {c['page']}) — {c['chunk']}"
                          for i, c in enumerate(citations, 1))
    return dict(answer=answer, citations=citations, grounded=True, confidence=None)
