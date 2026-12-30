"""Synthetic uploads against the real HTTP handlers and a disposable index."""
import io

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from api import main
from database import system_db
from agents.agents import PlannerAgent


@pytest.mark.parametrize("question, expected", [
    ("Why have West sales declined this month?", "both"),
    ("What are the drivers of customer churn?", "both"),
    ("Compare actuals against the targets in the PDF", "both"),
    ("According to the annual report, what was total revenue?", "rag_only"),
    ("List the conditions in our contract", "rag_only"),
    ("Show order count by customer", "sql_only"),
    ("Forecast sales for next quarter", "analytics_focus"),
    ("Who composed this opera?", "off_topic"),
])
def test_intent(question, expected):
    assert PlannerAgent().run({"question": question})["route"] == expected


@pytest.fixture
def client(tmp_path, monkeypatch, orchestrator):
    monkeypatch.setattr(system_db, "DB_PATH", tmp_path / "system.db")
    system_db.init_system_db()  # Mirror startup after switching to the fixture database.
    monkeypatch.setattr(main, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(main, "_SESSIONS", {})
    app = main.create_app(orchestrator=orchestrator)
    app.dependency_overrides[main.get_current_user] = lambda: "alice"
    with TestClient(app) as c:
        yield c


def pdf(*pages):
    buf = io.BytesIO()
    canvas = Canvas(buf)
    for text in pages:
        canvas.drawString(30, 720, text)
        canvas.showPage()
    canvas.save()
    return buf.getvalue()


def upload(client, name, data):
    response = client.post("/api/documents", files={"file": (name, data)})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["indexed"] and result["chunks"] > 0
    return "/api/documents/" + result["id"]


def test_two_pdfs_and_hybrid(client):
    path = upload(client, "West.pdf", pdf("Operations", "West budget INR 4930."))
    upload(client, "East.pdf", pdf("East budget INR 7260."))
    result = client.post(path + "/ask", json={"question": "What is the budget?"}).json()
    assert result["grounded"] and "4930" in result["answer"] and "7260" not in result["answer"]
    assert result["citations"][0]["page"] == 2
    result = client.post("/api/analysis", json={"question": "Compare budget in both PDFs"}).json()
    assert result["route"] == "rag_only" and result["grounded"]
    assert {c["source"] for c in result["citations"]} == {"West.pdf", "East.pdf"}
    result = client.post("/api/analysis", json={"question": "What is the budget in East.pdf?"}).json()
    assert "7260" in result["answer"] and "4930" not in result["answer"]
    result = client.post("/api/analysis", json={
        "question": "Compare database revenue by region with the budget in West.pdf",
        "parallel": True}).json()
    assert result["route"] == "both" and result["results"]
    assert "4930" in result["analysis"] and "7260" not in result["analysis"]


def test_no_evidence_and_delete(client):
    path = upload(client, "profile.txt", b"Mobile: 555-0107")
    result = client.post("/api/analysis", json={"question": "What is the phone number?"}).json()
    assert "555-0107" in result["answer"]
    for q in ["Passport expiry?", "What is the mobile in unknown.pdf?"]:
        data = client.post(path + "/ask", json={"question": q}).json()
        assert not data["grounded"] and not data["citations"]
    assert client.post(path + "/reindex").json()["chunks"] == 1
    assert client.delete(path).status_code == 200
    assert client.get(path).status_code == 404
    with system_db._get_connection() as db:
        assert db.execute("SELECT count(*) FROM document_chunks").fetchone()[0] == 0


def test_two_accounts_same_filename(client):
    path = upload(client, "plans.txt", b"Project code Jasper")
    client.app.dependency_overrides[main.get_current_user] = lambda: "bob"
    assert client.get("/api/documents").json() == []
    assert client.get(path).status_code == 404
    assert client.post(path + "/ask", json={"question": "Project code?"}).status_code == 404
    assert client.post(path + "/reindex").status_code == 404
    assert client.delete(path).status_code == 404
    upload(client, "plans.txt", b"Project code Amber")
    result = client.post("/api/analysis", json={"question": "Project code in plans.txt?"})
    assert "Amber" in result.text and "Jasper" not in result.text


@pytest.mark.parametrize("name, content", [
    ("blank.pdf", pdf("")), ("bad.pdf", b"invalid"), ("empty.txt", b"  "),
    ("empty.csv", b"\n"), ("../unsafe.txt", b"text"),
])
def test_no_false_success(client, name, content):
    assert client.post("/api/documents", files={"file": (name, content)}).status_code == 422
    assert client.get("/api/documents").json() == []


def test_search_and_preview(client):
    path = upload(client, "projects.txt", b"Pilot is in Pune")
    assert client.get(path).json()["chunks"][0]["text"] == "Pilot is in Pune"
    result = client.post("/api/documents/search", json={"question": "Show document overview"})
    assert "Pune" in result.json()["answer"]
    assert client.get("/api/monitoring").json()["rag_chunks"] == 1
    assert client.post("/api/documents/search", json={"question": ""}).status_code == 400


def test_optional_reranking():
    from rag.scoped import rerank

    class Local:
        provider = "sentence-transformers"

        def embed_batch(self, texts):
            assert texts == ["query", "first", "second"]
            return [[1, 0], [0, 1], [1, 0]]

    hits = [(1, {"chunk": "first"}), (1, {"chunk": "second"})]
    rerank(hits, "query", Local())
    assert hits[0][1]["chunk"] == "second"
