"""Hybrid scoring only over documents the caller is allowed to read."""
import logging
import numpy as np

log = logging.getLogger(__name__)


def model_key(embedder):
    provider = getattr(embedder, "provider", None)
    if provider in ("sentence-transformers", "transformers"):
        return f"{provider}/{getattr(embedder, 'model_name', 'local')}"
    return None


def vectors(embedder, texts):
    if not model_key(embedder) or not texts:
        return []
    output = []
    try:
        for offset in range(0, len(texts), 32):
            batch = texts[offset:offset+32]
            raw = np.asarray(embedder.embed_batch(batch), dtype="<f4")
            if raw.ndim != 2 or len(raw) != len(batch) or not np.isfinite(raw).all():
                return []
            lengths = np.linalg.norm(raw, axis=1, keepdims=True)
            if (lengths < 1e-8).any():
                return []
            output.extend(row.tobytes() for row in raw / lengths)
    except Exception as exc:
        log.warning("Embeddings unavailable (%s)", type(exc).__name__)
        return []
    return output


def candidates(conn, user, doc, match, query, model, overview):
    """Fuse independent BM25 and cosine ranks within one authorized file."""
    ids = {}
    args = [doc["id"], user]
    if match or overview:
        sql = "SELECT rowid FROM document_chunks WHERE doc_id=? AND owner=?"
        if match:
            sql += " AND document_chunks MATCH ? ORDER BY bm25(document_chunks), rowid"
            args.append(match)
        else:
            sql += " ORDER BY rowid"
        for rank, row in enumerate(conn.execute(sql + " LIMIT 12", args), 1):
            ids[row[0]] = 1 / (60 + rank)
    if query:
        vector = np.frombuffer(query[0], dtype="<f4")
        scores = []
        for row in conn.execute(
            "SELECT chunk_id, vector FROM passage_meta WHERE doc_id=? AND owner=? AND model=?",
            (doc["id"], user, model)):
            if not row[1] or len(row[1]) != vector.nbytes:
                continue
            score = float(vector @ np.frombuffer(row[1], dtype="<f4"))
            if .45 <= score <= 1.001:
                scores.append((score, row[0]))
        for rank, (_, key) in enumerate(sorted(scores, reverse=True)[:12], 1):
            ids[key] = ids.get(key, 0) + 1 / (60 + rank)
    for key, value in sorted(ids.items(), key=lambda item: -item[1])[:12]:
        row = conn.execute("""SELECT c.page, c.body, m.ocr FROM document_chunks c
            LEFT JOIN passage_meta m ON m.chunk_id=c.rowid AND m.doc_id=c.doc_id AND m.owner=c.owner
            WHERE c.rowid=? AND c.doc_id=? AND c.owner=?""", (key, doc["id"], user)).fetchone()
        if row:
            yield value, dict(source=doc["filename"], doc_id=doc["id"], page=row[0],
                              chunk=row[1], chunk_id=key, ocr=bool(row[2]))


def rank(hits, question, encoder):
    hits.sort(key=lambda h: -h[0])
    if encoder is None or not hits:
        return hits
    try:
        pool = hits[:32]
        scores = np.asarray(encoder.predict([(question, h[1]["chunk"]) for h in pool])).reshape(-1)
        if len(scores) == len(pool) and np.isfinite(scores).all():
            return sorted([(float(s), h[1]) for s, h in zip(scores, pool)], key=lambda h: -h[0])
    except Exception as exc:
        log.warning("Cross-encoder unavailable (%s)", type(exc).__name__)
    return hits


def verified(conn, user, hit):
    return bool(conn.execute("""SELECT 1 FROM document_chunks c JOIN documents d ON d.id=c.doc_id
        WHERE c.owner=? AND d.username=? AND c.doc_id=? AND d.filename=? AND c.rowid=?
        AND c.page=? AND c.body=?""", (user, user, hit["doc_id"], hit["source"], hit["chunk_id"],
                                       hit["page"], hit["chunk"])).fetchone())


def budget_difference(hits):
    """Compare two explicitly labeled, same-currency standalone values only."""
    import re
    from decimal import Decimal

    if len(hits) != 2 or any(h["ocr"] for h in hits):
        return ""
    pattern = (r"(?:[A-Za-z]+ )?budget\s*(?:is|:|=)?\s*(INR|USD|EUR|GBP|₹)\s*"
               r"(\d{1,14}(?:\.\d{1,2})?)\.?")
    matches = [re.fullmatch(pattern, h["chunk"].strip(), re.I) for h in hits]
    if not all(matches):
        return ""
    a, b = matches
    currency = a[1].upper()
    if currency != b[1].upper():
        return ""
    delta = Decimal(a[2]) - Decimal(b[2])
    if not delta:
        return "The two reported budget amounts are equal [1] [2]."
    higher, lower = (1, 2) if delta > 0 else (2, 1)
    return f"Budget [{higher}] exceeds [{lower}] by {currency} {abs(delta):,.2f}."
