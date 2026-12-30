"""Regression cases with real local OCR and isolated document registries."""
from io import BytesIO
import shutil

import pytest
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader

from database import system_db as db
from rag import evidence, scoped
from rag.pages import passages
from tests.integration.test_document_scope import client, upload


class Embed:
    provider = "sentence-transformers"
    model_name = "fixture"

    def embed_batch(self, texts):
        return [[1, 0] if "yearly" in t or "fee" in t else [0, 1] for t in texts]


def scan():
    import fitz
    with fitz.open() as doc:
        page = doc.new_page(width=550, height=140)
        page.insert_text((30, 73), "Project budget 84350", fontsize=34)
        png = page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
    out = BytesIO()
    pdf = Canvas(out)
    pdf.drawString(40, 700, "Introduction")
    pdf.showPage()
    pdf.drawImage(ImageReader(BytesIO(png)), 25, 480, width=550, height=140)
    pdf.save()
    return out.getvalue()


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Local Tesseract required")
def test_mixed_pdf_ocr(client):
    url = upload(client, "allocation.pdf", scan())
    response = client.post(url + "/ask", json={"question": "What is the budget?"}).json()
    assert "84350" in response["answer"]
    cite = response["citations"][0]
    assert cite["page"] == 2 and cite["ocr"] and "OCR" in response["answer"]


def test_no_ocr_no_partial_success(client, monkeypatch):
    monkeypatch.setattr("rag.pages.shutil.which", lambda _: None)
    r = client.post("/api/documents", files={"file": ("scan.pdf", scan())})
    assert r.status_code == 422 and "Tesseract" in r.text
    assert client.get("/api/documents").json() == []


def test_chunk_boundaries():
    body = ("Operational update. " * 44) + "Invoice ID 93845 payable within 30 days. " + ("More facts. " * 40)
    chunks = list(passages(body))
    assert all(c in body and len(c) <= 900 for c in chunks)
    assert any("Invoice ID 93845 payable within 30 days." in c for c in chunks)
    assert any(chunks[0][-70:] in c for c in chunks[1:])


def test_semantic_only_and_isolation(client, monkeypatch):
    pipeline = client.app.state.orchestrator.rag_agent.pipeline
    monkeypatch.setattr(pipeline, "embedder", Embed(), raising=False)
    url = upload(client, "rate.txt", b"The yearly cost is 7300")
    assert "7300" in scoped.search("alice", "fee", embedder=Embed())["answer"]
    assert not scoped.search("bob", "fee", embedder=Embed())["citations"]
    assert not scoped.search("alice", "fee")["citations"]
    client.post(url + "/reindex")
    with db._get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM passage_meta").fetchone()[0] == 1
    client.delete(url)
    with db._get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM passage_meta").fetchone()[0] == 0


def test_ranker_is_bounded_and_resilient():
    class Ranker:
        def predict(self, pairs):
            assert pairs == [("q", "first"), ("q", "second")]
            return [-1, 2]
    hits = [(1, {"chunk": "first"}), (.2, {"chunk": "second"})]
    assert evidence.rank(hits, "q", Ranker())[0][1]["chunk"] == "second"
    assert evidence.rank(hits, "q", object()) == hits


def test_citation_verification(client):
    upload(client, "a.txt", b"Budget 540")
    hit = scoped.search("alice", "budget")["citations"][0]
    with db._get_connection() as conn:
        assert evidence.verified(conn, "alice", hit)
        for k in ("chunk", "source", "page", "doc_id", "chunk_id"):
            assert not evidence.verified(conn, "alice", dict(hit, **{k: "wrong"}))
        assert not evidence.verified(conn, "bob", hit)


def test_incomplete_comparison(client):
    upload(client, "east.txt", b"Budget 455")
    upload(client, "west.txt", b"Schedule delayed")
    r = scoped.search("alice", "Compare budget in east.txt and west.txt")
    assert not r["grounded"] and "Incomplete comparison" in r["answer"]
    assert len(r["citations"]) == 1 and "west.txt" in r["answer"]


def test_bad_model_does_not_break_search(client, monkeypatch):
    class Broken(Embed):
        def embed_batch(self, texts):
            return [[float("nan")]] * len(texts)
    pipeline = client.app.state.orchestrator.rag_agent.pipeline
    monkeypatch.setattr(pipeline, "embedder", Broken(), raising=False)
    upload(client, "legal.txt", b"Renewal on Friday.")
    assert "Friday" in scoped.search("alice", "renewal", embedder=Broken())["answer"]


def test_comparison_with_cited_amounts(client):
    upload(client, "planA.txt", b"Budget INR 5400")
    upload(client, "planB.txt", b"Budget INR 8700")
    data = scoped.search("alice", "Compare budget in planA.txt and planB.txt")
    assert data["grounded"] and "INR 3,300.00" in data["answer"]
    cites = data["citations"]
    assert "[1]" in data["answer"] and "[2]" in data["answer"]
    assert not evidence.budget_difference([cites[0], dict(cites[1], ocr=True)])
    assert not evidence.budget_difference([cites[0], dict(cites[1], chunk="Budget USD 19")])
    assert not evidence.budget_difference([cites[0], dict(cites[1], chunk="Budget INR 70 million")])


def test_scan_provenance_in_preview(client):
    if not shutil.which("tesseract"):
        pytest.skip("Local Tesseract required")
    url = upload(client, "preview.pdf", scan())
    details = client.get(url).json()
    assert details["ocr_pages"] == [2] and details["chunks"][1]["ocr"]
    assert not details["chunks"][0]["ocr"]
