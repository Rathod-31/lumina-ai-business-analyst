"""Read-only portfolio app. Only server-built questions reach the graph."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

METRICS = {"revenue": "Total revenue", "units": "Total units sold", "orders": "Order count"}
GROUPS = ("region", "category", "segment", "quarter")
QUESTIONS = {f"{m}-{g}": f"{label} by {g}" for m, label in METRICS.items() for g in GROUPS}
QUESTIONS.update(
    products="Top 5 products by revenue",
    workflow="Find the highest revenue region, count its orders and show its units sold",
    budget="Compare database revenue by region with the budget in West.txt",
    policy="What is the travel allowance in Policy.txt?",
    missing="What is the parking code in Policy.txt?",
    hinglish="Har region ke top 2 products dikhao",
)
lock = Lock()


@asynccontextmanager
async def lifespan(app):
    # Dedicated process and disposable data. Never load a developer's account store.
    with TemporaryDirectory() as tmp:
        url = f"sqlite:///{tmp}/business.sqlite3"
        os.environ.update(APP_ENV="production", DEBUG="false", SQLITE_URL=url,
                          LUMINA_STORAGE_DIR=tmp, JWT_SECRET=secrets.token_urlsafe(48),
                          LANGSMITH_TRACING="false", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        from config.settings import settings
        from database import system_db
        if settings.SQLITE_URL != url or system_db.DB_PATH.parent != Path(tmp):
            raise RuntimeError("Start the demo in its own process")
        from api.access import provision
        from sample_data.generate import generate
        from database.connectors import make_connector
        from database.sql_safety import SQLSafetyValidator
        from agents.agents import PlannerAgent, SQLAgent, RAGAgent, AnalyticsAgent, VisualizationAgent, ReportAgent
        from graph.orchestrator import Orchestrator
        if generate(url=url)["counts"]["sales"] != 1000:
            raise RuntimeError("Unexpected sales data")
        provision("portfolio", "analyst", secrets.token_urlsafe(24))
        for name, text in [("West", "West budget INR 3500000."),
                           ("Policy", "The travel allowance is INR 4300 per month.")]:
            system_db.db_save_document(dict(id=name, user="portfolio", filename=name+".txt",
                                            indexed=True, chunk_count=1), [(1, text)])
        conn = make_connector(url)
        conn.connect()
        try:
            app.state.graph = Orchestrator(PlannerAgent(), SQLAgent(conn, SQLSafetyValidator("sqlite")),
                                           RAGAgent(), AnalyticsAgent(), VisualizationAgent(), ReportAgent())
            answer("revenue-region")
            yield
        finally:
            conn.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health():
    return {"status": "ok", "mode": "sample", "questions": len(QUESTIONS)}


@app.get("/demo/{key}")
def answer(key: str):
    if key not in QUESTIONS:
        raise HTTPException(404, "Select one of the sample questions")
    with lock:
        result = app.state.graph.run(QUESTIONS[key], document_owner="portfolio")
    status = result.get("verification")
    if status != ("no_evidence" if key == "missing" else "evidence_checked"):
        raise HTTPException(503, "Could not verify this result")
    return dict(question=QUESTIONS[key], status=status, route=result["route"],
                rows=result.get("results", []), analysis=result["analysis"], sql=result.get("sql", ""),
                sources=[dict(file=c["source"], page=c["page"], excerpt=c["chunk"])
                         for c in result.get("citations", [])])
