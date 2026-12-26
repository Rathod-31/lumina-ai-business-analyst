"""Run retrieval quality checks with installed local models and a temporary database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from database import system_db as db
from rag import evidence, scoped

PASSAGES = {
    "fees": "The yearly subscription costs INR 8400.",
    "hours": "The support office closes on Fridays.",
    "leave": "Staff are entitled to 21 days of paid vacation.",
    "refund": "Customers may return purchases within 14 days for a full refund.",
    "delivery": "Standard parcels arrive in three business days.",
    "location": "Our headquarters moved to Pune in 2022.",
}
CASES = [
    ("How much is the annual fee?", "fees"),
    ("How long is employee time off?", "leave"),
    ("When does the help desk shut?", "hours"),
    ("Where is the headquarters?", "location"),
    ("What is the refund window?", "refund"),
    ("When do standard parcels arrive?", "delivery"),
    ("How much does the yearly subscription cost?", "fees"),
    ("How long do I have to return purchases?", "refund"),
    ("What is the passport number?", None),
    ("Which bank financed the purchase?", None),
    ("What is the emergency phone number?", None),
    ("Who signed the insurance agreement?", None),
]


def main():
    from rag.embeddings.embedder import EmbeddingManager
    from rag.retrieval.reranker import ReRanker
    embedder = EmbeddingManager()
    encoder = ReRanker().cross_encoder
    if not evidence.model_key(embedder) or encoder is None:
        raise RuntimeError("Both local models must be available for this evaluation")
    with TemporaryDirectory() as temp, patch.object(db, "DB_PATH", Path(temp) / "test.db"):
        vectors = evidence.vectors(embedder, list(PASSAGES.values()))
        assert len(vectors) == len(PASSAGES)
        for (name, text), vector in zip(PASSAGES.items(), vectors):
            db.db_save_document(dict(id=name, user="eval", filename=name+".txt"),
                                [(1, text)], vectors=[vector], model=evidence.model_key(embedder))
        for mode in ("BM25", "hybrid"):
            correct = abstained = verified = count = 0
            for question, expected in CASES:
                result = scoped.search("eval", question, embedder=embedder if mode == "hybrid" else None,
                                       encoder=encoder if mode == "hybrid" else None)
                hits = result["citations"]
                for hit in hits:
                    count += 1
                    verified += int(hit["chunk"] == PASSAGES[hit["doc_id"]] and hit["page"] == 1)
                actual = hits[0]["doc_id"] if hits else None
                if expected is None:
                    abstained += int(not hits)
                else:
                    correct += int(expected == actual)
                if actual != expected:
                    print(mode, question, "expected", expected, "received", actual)
            print(mode, f"top1={correct}/8 abstentions={abstained}/4 verified={verified}/{count}")
            if mode == "hybrid" and (verified != count or correct < 7 or abstained < 4):
                raise SystemExit(1)


if __name__ == "__main__":
    main()
