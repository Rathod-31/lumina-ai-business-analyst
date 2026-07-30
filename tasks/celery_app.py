"""Celery app + async tasks (Phase 6.7/6.8).

Broker/backend come from settings (Redis). Task *functions* are plain callables
so they can be unit-tested without a running broker; `.delay()` is used in prod.
"""
from __future__ import annotations

from typing import Any, Dict

from celery import Celery

from config.settings import settings

celery_app = Celery("ai_business_analyst",
                    broker=settings.CELERY_BROKER_URL,
                    backend=settings.CELERY_RESULT_BACKEND)
celery_app.conf.update(task_track_started=True, task_time_limit=300)


def _index_document(path: str) -> Dict[str, Any]:
    """Core logic for document indexing (testable without Celery)."""
    from rag.loaders.loaders import PDFLoader, CSVLoader, WebLoader
    ext = path.rsplit(".", 1)[-1].lower()
    loader = {"pdf": PDFLoader(), "csv": CSVLoader(), "html": WebLoader()}.get(ext)
    if not loader:
        return {"path": path, "status": "unsupported"}
    doc = loader.load(path)
    return {"path": path, "status": "indexed", "chars": len(doc.content)}


def _generate_report(session_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return {"session_id": session_id, "status": "generated", "keys": list(payload.keys())}


@celery_app.task(name="tasks.index_document")
def index_document(path: str) -> Dict[str, Any]:
    return _index_document(path)


@celery_app.task(name="tasks.generate_report")
def generate_report(session_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _generate_report(session_id, payload)
