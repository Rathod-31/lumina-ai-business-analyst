"""FastAPI application — Lumina AI Business Analyst.

Full rewrite: orchestrator wired, all endpoints implemented, spec-compliant URLs.
Backwards compatible: keeps /api/auth/* AND adds /auth/*.
Session 10: Added GeneralChatAgent + /api/chat/general endpoints.
"""
from __future__ import annotations

import os
from dotenv import load_dotenv
load_dotenv()

import logging
from contextlib import asynccontextmanager
from fastapi import Response
from api.runtime import (LocalChecks, event, install_handlers, prepare_database,
                         rag_available, snapshot)

import json
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from fastapi import (Depends, FastAPI, File, Header, HTTPException, Query,
                     Request, UploadFile)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from api.schemas.schemas import (AnalysisRequest, AnalysisResponse,
                                  HealthResponse, Token, UserCredentials,
                                  DecisionAction, DecisionRequest, DecisionResponse,
                                  EvalRequest, EvalResponse, MemorySaveRequest, SimulateRequest)
from api import access
from api.security import (authenticate, create_access_token, decode_token,
                          register_user)
from config.settings import settings
from monitoring import tracing
from monitoring.metrics import (ACTIVE_SESSIONS,
                                metrics_payload)

# ── Phase 1 route modules ──────────────────────────────────────────────────────
from api.routes import forecasting as forecasting_routes
from api.routes import customer as customer_routes
from api.routes import anomaly as anomaly_routes
from api.routes import advanced_analytics as advanced_analytics_routes
from api.routes import graph as graph_routes
from api.routes import voice as voice_routes
from api.routes import governance_routes
from api.routes import llm_routes
from api.routes import mcp_routes
from api.routes import monitoring_routes
from api.routes import reports_enhanced
from rag import scoped
import re

# ── System Database Persistence ────────────────────────────────────────────────
from memory import turns
from database.system_db import (
    STORAGE_DIR,
    db_get_session, db_list_sessions,
    db_save_document, db_delete_document,
    db_save_report, db_list_reports
)

# ── Storage paths ──────────────────────────────────────────────────────────────
ROOT        = Path(__file__).resolve().parent.parent
DOCS_DIR    = STORAGE_DIR / "documents"
REPORTS_DIR = STORAGE_DIR / "reports"
DOCS_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# ── Fallback in-memory registries & persistence ──────────────────────────────────

_SESSIONS:  Dict[str, Dict[str, Any]] = {}



# ── Module-level RAG pipeline singleton ───────────────────────────────────────
_RAG_PIPELINE: Optional[Any] = None




# ═══════════════════════════════════════════════════════════════════════════════
# RAG pipeline factory
# ═══════════════════════════════════════════════════════════════════════════════
def _build_rag_pipeline(llm_manager=None):
    """Wire EnterpriseRAGPipeline (12-stage enterprise pipeline) with:
      - ChromaVectorStore / InMemoryVectorStore fallback
      - EmbeddingManager (sentence-transformers / transformers fallback)
      - SmartChunker & HybridRetriever (RRF)
      - ReRanker (CrossEncoder)
      - RAGAnswerGenerator & RAGGuardrails
    """
    global _RAG_PIPELINE
    _RAG_PIPELINE = None
    try:
        from rag.pipeline.enterprise_pipeline import EnterpriseRAGPipeline
        from rag.vectorstores.chroma_store import ChromaVectorStore
        from rag.embeddings.embedder import EmbeddingManager
        from rag.retrieval.reranker import ReRanker

        def _llm_fn(prompt: str) -> str:
            if llm_manager is not None:
                try:
                    from llm.base import LLMMessage
                    prompt = access.mask(prompt)
                    resp = llm_manager.generate(
                        question=prompt,
                        messages=[LLMMessage("user", prompt)],
                    )
                    return resp.text
                except Exception as e:
                    event("llm_failed", logging.WARNING, error=type(e).__name__)
                    return "[LLM response unavailable]"
            return "LLM manager not passed to RAG pipeline."

        embedder = EmbeddingManager()
        store = ChromaVectorStore(persist_dir=str(STORAGE_DIR / "chromadb"), collection_name="lumina_documents")
        reranker = ReRanker(llm_fn=_llm_fn)

        pipeline = EnterpriseRAGPipeline(
            embedder=embedder,
            vector_store=store,
            llm_fn=_llm_fn,
            reranker=reranker,
        )
        _RAG_PIPELINE = pipeline
        print("[rag] EnterpriseRAGPipeline built successfully (ChromaVectorStore + HybridRetriever + ReRanker)")
        return pipeline

    except Exception as e:
        event("rag_unavailable", logging.WARNING, error=type(e).__name__)
        return _StubRAGPipeline()


class _StubRAGPipeline:
    """Fallback when RAG dependencies are unavailable."""

    def run(self, question: str):
        from types import SimpleNamespace
        return SimpleNamespace(
            answer=(
                "RAG pipeline not fully configured. "
                "Upload documents via POST /api/documents to enable RAG."
            ),
            citations=[],
            grounded=False,
            num_chunks=0,
        )

    def index(self, docs) -> int:
        return 0


# ═══════════════════════════════════════════════════════════════════════════════
# Auth dependency
# ═══════════════════════════════════════════════════════════════════════════════
def get_current_user(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    sub = decode_token(authorization.split(" ", 1)[1])
    if not sub:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    request.state.actor = sub
    return sub


# ═══════════════════════════════════════════════════════════════════════════════
# Rate limiter
# ═══════════════════════════════════════════════════════════════════════════════
def staff(request: Request, user: str = Depends(get_current_user)):
    request.state.role = access.role(user)
    if request.state.role == "member":
        raise HTTPException(403, "Analyst access required")
    return user


def administrator(request: Request, user: str = Depends(staff)):
    if request.state.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user


class RateLimiterMiddleware:
    """A bounded sliding window per client, shared across both authentication aliases."""
    def __init__(self, per_minute):
        from threading import Lock
        self.lock = Lock()
        self.per_minute = per_minute
        self._hits = {}

    def check(self, client):
        with self.lock:
            now = time.monotonic()
            if client not in self._hits and len(self._hits) >= 10000:
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - 60}
                if len(self._hits) >= 10000:
                    return False
            dq = self._hits.setdefault(client, deque())
            while dq and dq[0] <= now - 60:
                dq.popleft()
            if len(dq) >= self.per_minute:
                return False
            dq.append(now)
            return True


def _build_orchestrator():
    connector = None
    try:
        prepare_database(settings)
        from agents.agents import (AnalyticsAgent, PlannerAgent, RAGAgent,
                                   ReportAgent, SQLAgent, VisualizationAgent,
                                   DecisionIntelligenceAgent)
        from database.connectors import make_connector
        from database.sql_safety import SQLSafetyValidator
        from graph.orchestrator import Orchestrator

        # ── LLM manager ───────────────────────────────────────────────────────
        llm_manager = None
        try:
            from llm.manager import LLMManager, build_default_chain
            clients = build_default_chain()
            if clients:
                llm_manager = LLMManager(clients=clients)
        except Exception as e:
            print(f"[orchestrator] LLM manager unavailable: {type(e).__name__}")

        # ── Database connector ─────────────────────────────────────────────────
        db_url    = settings.SQLITE_URL
        connector = make_connector(db_url)
        connector.connect()

        safety = SQLSafetyValidator(
            dialect="sqlite",
            max_rows=settings.SQL_MAX_ROWS,
            timeout_seconds=settings.SQL_QUERY_TIMEOUT_SECONDS,
        )

        # ── Schema registry ────────────────────────────────────────────────────
        registry = None
        try:
            from database.schema_registry import SchemaRegistry
            registry = SchemaRegistry(connector=connector)
            registry.discover()
        except Exception as e:
            print(f"[orchestrator] schema registry unavailable: {type(e).__name__}")

        # ── Semantic layer ─────────────────────────────────────────────────────
        semantic = None
        try:
            from database.semantic_layer import SemanticLayer
            semantic = SemanticLayer()
        except Exception as e:
            print(f"[orchestrator] semantic layer unavailable: {type(e).__name__}")

        # ── Real RAG pipeline ──────────────────────────────────────────────────
        rag_pipeline = _build_rag_pipeline(llm_manager=llm_manager)

        # ── Agents ────────────────────────────────────────────────────────────
        planner   = PlannerAgent(llm=llm_manager)
        planner.embedder = getattr(rag_pipeline, "embedder", None)
        sql_agent = SQLAgent(
            connector=connector,
            safety=safety,
            semantic_layer=semantic,
            registry=registry,
            llm=llm_manager,
        )
        rag_agent      = RAGAgent(pipeline=rag_pipeline, llm=llm_manager)
        analytics      = AnalyticsAgent(llm=llm_manager)
        viz            = VisualizationAgent()
        report_ag      = ReportAgent()
        decision_agent = DecisionIntelligenceAgent(llm=llm_manager)

        orch = Orchestrator(
            planner=planner,
            sql_agent=sql_agent,
            rag_agent=rag_agent,
            analytics=analytics,
            viz=viz,
            report=report_ag,
            decision_agent=decision_agent,
        )
        print("[orchestrator] built successfully")
        return orch, connector

    except Exception as e:
        if connector is not None:
            connector.close()
        event("startup_failed", logging.ERROR, error=type(e).__name__)
        return None, None


# ═══════════════════════════════════════════════════════════════════════════════
# Health checker
# ═══════════════════════════════════════════════════════════════════════════════
def create_app(orchestrator=None, health_checker=None, connector=None) -> FastAPI:
    owns_connector = orchestrator is None and connector is None

    @asynccontextmanager
    async def lifespan(instance):
        event("startup", state=snapshot(instance.state)[0])
        try:
            yield
        finally:
            if owns_connector and instance.state.connector is not None:
                instance.state.connector.close()
            event("shutdown")

    app = FastAPI(title="Lumina AI Business Analyst", version="1.0.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Initialize tracing (LangSmith) ───────────────────────────────────────
    tracing.setup_tracing()

    # ── Register Phase 1 route modules ────────────────────────────────────────
    app.include_router(forecasting_routes.router,        prefix="/api/forecast", dependencies=[Depends(staff)])
    print(f"[routes] Registered forecasting router — total app routes: {len(app.routes)}")
    app.include_router(customer_routes.router,           prefix="/api/customer", dependencies=[Depends(staff)])
    print(f"[routes] Registered customer router — total app routes: {len(app.routes)}")
    app.include_router(anomaly_routes.router,            prefix="/api/anomaly", dependencies=[Depends(staff)])
    print(f"[routes] Registered anomaly router — total app routes: {len(app.routes)}")
    app.include_router(advanced_analytics_routes.router, prefix="/api/analytics", dependencies=[Depends(staff)])
    print(f"[routes] Registered advanced_analytics router — total app routes: {len(app.routes)}")
    app.include_router(graph_routes.router,              prefix="/api/graph", dependencies=[Depends(administrator)])
    print(f"[routes] Registered graph router — total app routes: {len(app.routes)}")
    app.include_router(voice_routes.router,              prefix="/api/voice", dependencies=[Depends(staff)])
    print(f"[routes] Registered voice router — total app routes: {len(app.routes)}")
    app.include_router(governance_routes.router,         prefix="/api/governance", dependencies=[Depends(administrator)])
    print(f"[routes] Registered governance router — total app routes: {len(app.routes)}")
    app.include_router(llm_routes.router,                prefix="/api/llm", dependencies=[Depends(administrator)])
    print(f"[routes] Registered llm router — total app routes: {len(app.routes)}")
    app.include_router(mcp_routes.router,                prefix="/api/mcp")
    print(f"[routes] Registered mcp router — total app routes: {len(app.routes)}")
    app.include_router(monitoring_routes.router,         prefix="/api/monitoring", dependencies=[Depends(administrator)])
    print(f"[routes] Registered monitoring router — total app routes: {len(app.routes)}")
    app.include_router(reports_enhanced.router,          prefix="/api/reports/enhanced", dependencies=[Depends(administrator)])
    print(f"[routes] Registered reports_enhanced router — total app routes: {len(app.routes)}")

    if settings.WORKSPACE_READ_ENABLED:
        from api.routes.private_workspace import WorkspaceConfig, build_workspace_router
        app.include_router(build_workspace_router(WorkspaceConfig(
            settings.SUPABASE_URL, settings.SUPABASE_PUBLISHABLE_KEY)))

    # ── Build orchestrator ────────────────────────────────────────────────────
    if orchestrator is None:
        orchestrator, built_conn = _build_orchestrator()
        if connector is None:
            connector = built_conn

    if health_checker is None and connector is not None:
        health_checker = LocalChecks(connector, (STORAGE_DIR, DOCS_DIR, REPORTS_DIR),
                                     getattr(getattr(orchestrator, "rag_agent", None), "pipeline", None))

    app.state.orchestrator   = orchestrator
    app.state.health_checker = health_checker
    app.state.connector      = connector

    install_handlers(app, RateLimiterMiddleware(settings.API_RATE_LIMIT_PER_MIN),
                     RateLimiterMiddleware(settings.AUTH_RATE_LIMIT_PER_MIN))

    @app.get("/live")
    def live():
        return {"status": "alive"}

    @app.head("/health", include_in_schema=False)
    @app.get("/ready", response_model=HealthResponse)
    @app.get("/health", response_model=HealthResponse)
    def health(response: Response):
        status, comps = snapshot(app.state)
        if status == "unavailable":
            response.status_code = 503
        ts = tracing.status()
        comps["langsmith"] = bool(ts.get("langsmith_enabled"))
        comps["opentelemetry"] = bool(ts.get("otel_enabled"))
        return HealthResponse(status=status, components=comps)

    @app.get("/metrics")
    def metrics(user: str = Depends(administrator)):
        return PlainTextResponse(metrics_payload(), media_type="text/plain")

    # =========================================================================
    # AUTH
    # =========================================================================
    def _register(creds: UserCredentials, request: Request) -> Token:
        if access.restricted():
            raise HTTPException(403, "Account provisioning requires an operator")
        if not access.valid_account(creds.username, creds.password):
            raise HTTPException(422, "Use a named account and at least 12 password characters, up to 72 bytes")
        if not register_user(creds.username, creds.password):
            raise HTTPException(409, "Account unavailable")
        request.state.actor = creds.username
        return Token(access_token=create_access_token(creds.username))

    def _login(creds: UserCredentials, request: Request) -> Token:
        if (creds.username.casefold() in {"admin", "guest"} or not creds.username.strip()
                or len(creds.username) > 96 or not creds.password or len(creds.password.encode()) > 72
                or not authenticate(creds.username, creds.password)):
            raise HTTPException(401, "Invalid credentials")
        request.state.actor = creds.username
        return Token(access_token=create_access_token(creds.username))

    @app.get("/api/auth/options")
    def auth_options():
        return {"registration": not access.restricted()}

    @app.get("/api/auth/me")
    def current_account(user: str = Depends(get_current_user)):
        return {"username": user, "role": access.role(user)}

    app.post("/api/auth/register", response_model=Token)(_register)
    app.post("/api/auth/login",    response_model=Token)(_login)
    app.post("/auth/register",     response_model=Token)(_register)
    app.post("/auth/login",        response_model=Token)(_login)

    # =========================================================================
    def session_key(user, session_id):
        import hashlib
        return hashlib.sha256(json.dumps([user, session_id]).encode()).hexdigest()

    def run_turn(user, session_id, question, parallel=False, approval_id=None, approve=None):
        if not question.strip() or len(question) > 2000:
            raise HTTPException(400, "Question must contain 1 to 2000 characters")
        key = session_key(user, session_id)
        if len(session_id) > 128:
            raise HTTPException(422, "Session ID too long")
        revision = turns.begin(key)
        scoped_session = bool(session_id.strip() and session_id != "default")
        previous = turns.recent(db_get_session(key), user) if scoped_session else None
        from graph.approval import InvalidApproval
        try:
            state = app.state.orchestrator.run(
                question.strip(), thread_id=key + ":" + revision, parallel=parallel, document_owner=user,
                previous=previous, approval_id=approval_id, approve=approve)
        except InvalidApproval:
            raise HTTPException(409, "Confirmation invalid or expired. Submit the question again.")
        if state.get("route") == "approval":
            return state
        if scoped_session:
            state["conversation"] = turns.summarize(state, previous)
        if not turns.commit(key, revision, user, question, state):
            raise HTTPException(409, "Conversation changed or was cleared. Please retry.")
        return state

    @app.post("/api/analysis", response_model=AnalysisResponse)
    def analyze(req: AnalysisRequest, user: str = Depends(get_current_user)):
        if not app.state.orchestrator:
            raise HTTPException(status_code=503, detail="orchestrator not configured")
        ACTIVE_SESSIONS.inc()
        t0 = time.time()
        try:
            st = run_turn(user, req.session_id, req.question, req.parallel, req.approval_id, req.approve)
        finally:
            ACTIVE_SESSIONS.dec()

        total_time = round(time.time() - t0, 2)
        route = st.get("route", "sql_only")
        answer_type = st.get("answer_type", "data_analysis")
        metadata = st.get("response_metadata", {})
        results = st.get("results", []) or []
        cols = list(results[0].keys()) if results and isinstance(results[0], dict) else []
        citations = st.get("citations", []) or []

        # Build response based on answer type
        resp_kwargs = {
            "question": req.question,
            "context_used": bool(st.get("context_used")),
            "context_summary": st.get("conversation", {}).get("summary", []),
            "resolved_question": st.get("question"),
            "route": route,
            "answer_type": answer_type,
            "processing_time": total_time,
            "agents_used": metadata.get("agents_used", []),
            "route_reason": st.get("route_reason", ""),
            "sql": st.get("sql", ""),
            "row_count": len(results),
            "analysis": st.get("analysis", ""),
            "charts": st.get("charts", []),
            "citations": citations,
            "results": results,
            "columns": cols,
            "hitl_flag": st.get("hitl_flag", False),
            "approval_id": st.get("approval_id"),
            "verification": st.get("verification", "not_applicable"),
            "execution_trace": st.get("execution_trace", []),
            "task_results": st.get("task_results", []), "tool_plan": st.get("tool_plan", {}), "usage": st.get("usage", {}),
            "retries": st.get("retries", 0),
            "corrected": st.get("corrected", False),
            "summary": st.get("analysis", ""),
            "insights": st.get("insights", []),
            "statistics": st.get("memory", {}).get("stats", {}),
            "confidence": st.get("confidence"),
            "sources": ["database"] if st.get("sql_valid") else [],
            "recommended_actions": st.get("recommended_actions", []),
        }

        if answer_type == "document_qa":
            resp_kwargs.update({
                "answer": st.get("analysis", ""),
                "grounded": st.get("grounded", True if citations else False),
                "num_chunks_used": len(citations),
                "sources_consulted": list(set([c.get("source", "") for c in citations if c.get("source")])),
                "key_facts_extracted": st.get("insights", []),
            })

        elif answer_type == "hybrid_analysis":
            resp_kwargs.update({
                "database_result": {
                    "sql": st.get("sql", ""),
                    "rows": results,
                    "charts": st.get("charts", []),
                    "statistics": st.get("memory", {}).get("stats", {}),
                },
                "document_result": {
                    "answer": st.get("rag_answer", st.get("analysis", "")),
                    "citations": citations,
                    "grounded": st.get("grounded", True if citations else False),
                },
                "synthesis": st.get("analysis", ""),
            })

        elif answer_type == "advanced_analytics":
            resp_kwargs.update({
                "analysis_type": st.get("analytics_type", "general"),
                "predictions": st.get("predictions", []),
                "models_used": st.get("models", []),
                "anomalies_detected": st.get("anomalies", []),
                "recommendations": st.get("recommendations", []),
            })

        elif answer_type == "off_topic_redirect":
            resp_kwargs.update({
                "summary": "This question is outside my business analyst scope.",
                "answer": st.get("analysis", ""),
                "suggested_questions": [
                    "What is total revenue by region?",
                    "Summarize our latest strategy document",
                    "Forecast revenue for next quarter",
                    "Show top 10 customers by revenue",
                ],
                "confidence": 1.0,
            })

        if route in ("general", "clarify", "approval", "calculator"):
            resp_kwargs["answer"] = st["analysis"]
        if route in ("rag_only", "both", "off_topic", "general", "clarify"):
            resp_kwargs["confidence"] = None
            resp_kwargs["grounded"] = bool(st.get("grounded") and citations)
            sources = sorted({c["source"] for c in citations if c.get("source")})
            resp_kwargs["sources"] = (["database"] if route == "both" and results else []) + sources
        return AnalysisResponse(**resp_kwargs)

    @app.get("/api/analysis/stream")
    def analyze_stream(
        question:   str,
        session_id: str = "default",
        parallel:   bool = False,
        user:       str = Depends(get_current_user),
    ):
        if not app.state.orchestrator:
            raise HTTPException(status_code=503, detail="orchestrator not configured")

        def gen():
            yield f"event: start\ndata: {json.dumps({'question': question})}\n\n"
            try:
                st = run_turn(user, session_id, question, parallel)
                analysis = st.get("analysis", "") or "No analysis produced."
                for word in analysis.split():
                    yield f"event: token\ndata: {json.dumps({'token': word + ' '})}\n\n"
                rep   = st.get("report", {})
                res_rows = st.get("results", []) or []
                res_cols = list(res_rows[0].keys()) if res_rows and isinstance(res_rows[0], dict) else []
                final = {
                    "sql":       st.get("sql", ""),
                    "row_count": rep.get("row_count", len(res_rows)),
                    "charts":    st.get("charts", []),
                    "citations": st.get("citations", []),
                    "results":   res_rows,
                    "columns":   res_cols,
                    "route":     st.get("route", ""),
                    "context_used": bool(st.get("context_used")),
                    "resolved_question": st.get("question"),
                    "context_summary": st.get("conversation", {}).get("summary", []),
                    "hitl_flag": st.get("hitl_flag", False),
                    "approval_id": st.get("approval_id"),
                    "verification": st.get("verification"),
                    "execution_trace": st.get("execution_trace", []),
                    "task_results": st.get("task_results", []), "tool_plan": st.get("tool_plan", {}), "usage": st.get("usage", {}),
                    "retries": st.get("retries", 0),
                    "corrected": st.get("corrected", False),
                    "answer_type": st.get("answer_type"),
                }
                yield f"event: done\ndata: {json.dumps(final)}\n\n"
            except Exception as e:
                event("stream_failed", logging.ERROR, error=type(e).__name__)
                yield 'event: error\ndata: {"error":"Analysis failed"}\n\n'

        return StreamingResponse(gen(), media_type="text/event-stream")


    # =========================================================================
    # Document evidence is always scoped to the authenticated owner.
    def get_owned(user, doc_id):
        for doc in scoped.owned(user):
            if doc["id"] == doc_id:
                return doc
        raise HTTPException(404, "Document not found")

    def document_path(doc):
        path = DOCS_DIR / (doc["id"] + "_" + doc["filename"])
        if path.resolve().parent != DOCS_DIR.resolve() or path.is_symlink():
            raise HTTPException(422, "Invalid storage path")
        return path

    def index_file(doc, content):
        try:
            scanned = []
            chunks = scoped.extract(content, doc["filename"], scanned)
        except scoped.ScanError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception:
            raise HTTPException(422, "No readable text. Check the format or run OCR on scanned pages.")
        doc.update(indexed=True, index_error=None, chunk_count=len(chunks))
        pipeline = getattr(getattr(app.state.orchestrator, "rag_agent", None), "pipeline", None)
        embedder = getattr(pipeline, "embedder", None)
        vectors = scoped.evidence.vectors(embedder, [body for _, body in chunks])
        db_save_document(doc, chunks, vectors=vectors, model=scoped.evidence.model_key(embedder),
                         scanned=scanned)
        doc.update(ocr_pages=scanned, search_mode="hybrid" if vectors else "full_text")
        return {**doc, "doc_id": doc["id"], "chunks": len(chunks), "status": "indexed"}

    @app.post("/api/documents")
    def upload_document(file: UploadFile = File(...), user: str = Depends(get_current_user)):
        import hashlib
        filename = file.filename or ""
        if not re.fullmatch(r"[\w .()-]{1,180}", filename):
            raise HTTPException(422, "Use a plain filename without path separators")
        if Path(filename).suffix.lower() not in scoped.DocumentParser.SUPPORTED_FORMATS:
            raise HTTPException(415, "Unsupported document type")
        limit = 10 * 1024 * 1024
        content = file.file.read(limit + 1)
        if len(content) > limit:
            raise HTTPException(413, "Maximum upload size is 10 MiB")
        digest = hashlib.sha256(content).digest()
        for existing in scoped.owned(user):
            path = document_path(existing)
            if existing["filename"].casefold() == filename.casefold() or (
                existing["size_bytes"] == len(content) and path.is_file()
                and hashlib.sha256(path.read_bytes()).digest() == digest
            ):
                raise HTTPException(409, "This filename or content already exists in your documents")
        doc = dict(id=str(uuid.uuid4()), filename=filename, user=user,
                   size_bytes=len(content), source_type=file.content_type or "unknown",
                   created_at=datetime.utcnow().isoformat())
        path = document_path(doc)
        try:
            path.write_bytes(content)
            return index_file(doc, content)
        except Exception:
            path.unlink(missing_ok=True)
            raise

    @app.get("/api/documents")
    def list_documents(user: str = Depends(get_current_user)):
        return scoped.owned(user)

    def document_search(user, question, doc_id=None):
        if not isinstance(question, str) or not question.strip():
            raise HTTPException(400, "Question is required")
        agent = getattr(app.state.orchestrator, "rag_agent", None)
        pipeline = getattr(agent, "pipeline", None)
        return scoped.search(user, question, doc_id, getattr(pipeline, "embedder", None),
                             getattr(getattr(pipeline, "reranker", None), "cross_encoder", None))

    @app.post("/api/documents/search")
    def search_documents(payload: Dict[str, Any], user: str = Depends(get_current_user)):
        return document_search(user, payload.get("question"))

    @app.post("/api/documents/{doc_id}/reindex")
    def reindex_document(doc_id: str, user: str = Depends(get_current_user)):
        doc = get_owned(user, doc_id)
        path = document_path(doc)
        if not path.is_file():
            raise HTTPException(404, "Original file missing")
        return index_file(doc, path.read_bytes())

    @app.get("/api/documents/{doc_id}")
    def get_document_details(doc_id: str, user: str = Depends(get_current_user)):
        doc = get_owned(user, doc_id)
        with scoped.db._get_connection() as conn:
            rows = conn.execute("""SELECT c.page, c.body, m.ocr, m.model FROM document_chunks c
                LEFT JOIN passage_meta m ON m.chunk_id=c.rowid AND m.doc_id=c.doc_id AND m.owner=c.owner
                WHERE c.doc_id=? AND c.owner=? ORDER BY c.rowid""", (doc_id, user)).fetchall()
        chunks = [dict(id=f"{doc_id}_{i}", index=i, text=r["body"], page=r["page"],
                       ocr=bool(r["ocr"]), char_count=len(r["body"])) for i, r in enumerate(rows)]
        text = "\n".join(c["text"] for c in chunks)
        return dict(**doc, text_preview=text[:2000], text_length=len(text), chunks=chunks,
                    chunks_retrieved=len(chunks), embedding_model=rows[0]["model"] if rows else None,
                    ocr_pages=sorted({r["page"] for r in rows if r["ocr"]}),
                    vector_store="SQLite" if rows and rows[0]["model"] else None)

    @app.post("/api/documents/{doc_id}/ask")
    def ask_about_document(doc_id: str, payload: Dict[str, Any], user: str = Depends(get_current_user)):
        doc = get_owned(user, doc_id)
        question = payload.get("question")
        if not isinstance(question, str) or not question.strip():
            raise HTTPException(400, "Question is required")
        if not doc["indexed"]:
            raise HTTPException(409, "Reindex this document before asking questions")
        return dict(question=question, document_id=doc_id, document_name=doc["filename"],
                    **document_search(user, question, doc_id))

    @app.delete("/api/documents/{doc_id}")
    def delete_document(doc_id: str, user: str = Depends(get_current_user)):
        doc = get_owned(user, doc_id)
        path = document_path(doc)
        db_delete_document(doc_id)
        path.unlink(missing_ok=True)
        return {"status": "deleted", "id": doc_id}

    # =========================================================================
    # DATABASES
    # =========================================================================
    @app.get("/api/databases/schema")
    def db_schema(user: str = Depends(staff)):
        if not app.state.connector:
            raise HTTPException(status_code=503, detail="database not configured")
        conn   = app.state.connector
        tables = []
        for name in conn.list_tables():
            try:
                meta = conn.get_schema(name)
                try:
                    rows  = conn.execute(f'SELECT COUNT(*) AS c FROM "{name}"')
                    count = rows[0].get("c", 0) if rows else 0
                except Exception:
                    count = 0
                tables.append({
                    "name":      name,
                    "columns":   meta.get("columns", []),
                    "row_count": count,
                })
            except Exception as e:
                tables.append({
                    "name": name, "columns": [], "row_count": 0, "error": "Schema unavailable"
                })
        return {"tables": tables}

    @app.post("/api/databases/query")
    def db_query(payload: Dict[str, Any], user: str = Depends(administrator)):
        if not app.state.connector:
            raise HTTPException(status_code=503, detail="database not configured")
        sql = payload.get("sql")
        if not isinstance(sql, str) or len(sql) > 16000:
            raise HTTPException(400, "Invalid query")
        sql = sql.strip()
        if not sql:
            raise HTTPException(status_code=400, detail="sql required")
        try:
            from database.sql_safety import SQLSafetyValidator
            validator = SQLSafetyValidator(
                dialect="sqlite",
                max_rows=settings.SQL_MAX_ROWS,
                timeout_seconds=settings.SQL_QUERY_TIMEOUT_SECONDS,
            )
            res = validator.validate(sql)
            if not res.ok:
                raise HTTPException(
                    status_code=400, detail="Query rejected by read policy"
                )
            safe_sql = res.sanitized_sql
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "Query validation unavailable") from None
        try:
            rows = app.state.connector.execute(safe_sql)
        except Exception as e:
            raise HTTPException(400, "Query execution failed") from None
        columns = list(rows[0].keys()) if rows else []
        return {
            "rows": rows, "columns": columns, "count": len(rows), "sql": safe_sql
        }

    @app.get("/api/databases")
    def list_databases(user: str = Depends(staff)):
        return {"databases": [
            {
                "name":    "business",
                "dialect": "sqlite",
                "url":     "sqlite:///" + settings.business_path.name,
            }
        ]}

    # =========================================================================
    # REPORTS (original — enhanced versions at /api/reports/enhanced/*)
    # =========================================================================
    @app.post("/api/reports/generate")
    def generate_report(
        payload: Dict[str, Any],
        user:    str = Depends(get_current_user),
    ):
        session_id = payload.get("session_id", "default")
        formats    = payload.get("formats", ["pdf", "html", "json", "markdown"])

        key = session_key(user, session_id)
        turns.prepare()
        sess = db_get_session(key)
        if not sess:
            # Only allow pre-upgrade lookups with a matching owner.
            sess = db_get_session(session_id)
        if not sess or sess.get("user") != user:
            raise HTTPException(
                status_code=404, detail=f"session not found: {session_id}"
            )

        state       = sess["state"]
        report_data = state.get("report") or {
            "title":     f"Analysis: {sess['question']}",
            "analysis":  state.get("analysis", ""),
            "sql":       state.get("sql", ""),
            "row_count": len(state.get("results", [])),
            "charts":    state.get("charts", []),
            "citations": state.get("citations", []),
        }

        try:
            from reports.generators import ALL_GENERATORS
        except Exception as e:
            raise HTTPException(
                status_code=500, detail=f"report generators unavailable: {type(e).__name__}"
            )

        report_id = str(uuid.uuid4())
        paths:  Dict[str, str] = {}
        errors: Dict[str, str] = {}

        for fmt in formats:
            gen_class = ALL_GENERATORS.get(fmt)
            if not gen_class:
                errors[fmt] = "unknown format"
                continue
            try:
                gen      = gen_class()
                ext      = getattr(gen, "ext", fmt)
                out_path = REPORTS_DIR / f"{report_id}.{ext}"
                gen.generate(report_data, str(out_path))
                paths[fmt] = f"/api/reports/download/{report_id}.{ext}"
            except Exception as e:
                errors[fmt] = "Report generation failed"

        record = {
            "id":         report_id,
            "title":      report_data.get("title", "Report"),
            "session_id": session_id,
            "formats":    list(paths.keys()),
            "paths":      paths,
            "created_at": datetime.utcnow().isoformat(),
            "user":       user,
        }
        db_save_report(record)
        return {"report_id": report_id, "paths": paths, "errors": errors, **record}

    @app.get("/api/reports/history")
    def reports_history(user: str = Depends(get_current_user)):
        return db_list_reports(user)

    @app.get("/api/reports")
    def list_reports_alias(user: str = Depends(get_current_user)):
        return db_list_reports(user)


    @app.get("/api/reports/download/{filename}")
    def download_report(filename: str, user: str = Depends(get_current_user)):
        link = "/api/reports/download/" + filename
        path = REPORTS_DIR / filename
        if (path.is_symlink() or path.resolve().parent != REPORTS_DIR.resolve() or not path.is_file() or
                not any(link in report["paths"].values() for report in db_list_reports(user))):
            raise HTTPException(status_code=404, detail="report not found")
        return FileResponse(str(path), filename=filename, media_type="application/octet-stream")

    # =========================================================================
    # DIRECT CHAT & NARRATIVE GENERATION (BYPASSES SQL/RAG ROUTER)
    # =========================================================================
    @app.post("/api/chat/general")
    def general_chat(payload: Dict[str, Any], user: str = Depends(get_current_user)):
        question = payload.get("question")
        if not isinstance(question, str) or not question.strip() or len(question) > 2000:
            raise HTTPException(400, "Question must contain 1 to 2000 characters")
        question = question.strip()
        
        from tools.turn import suspicious
        from graph.conditions import needs_hitl
        if suspicious(question) or needs_hitl({"question": question}):
            raise HTTPException(403, "Use the analysis flow for sensitive questions")
        from agents.intent import conversational
        answer = conversational(question.lower().rstrip("?.! "))
        if not answer:
            planner = getattr(app.state.orchestrator, "planner", None)
            answer = planner._ask(question) if planner else None
        if not answer:
            raise HTTPException(503, "Language model unavailable")
        return {"answer": answer, "analysis": answer, "status": "success"}

    @app.post("/api/reports/narrative")
    def report_narrative(payload: Dict[str, Any], user: str = Depends(get_current_user)):
        return general_chat(payload, user)

    # =========================================================================
    # MONITORING (original summary endpoint)
    # =========================================================================
    @app.get("/api/monitoring")
    def monitoring_summary(user: str = Depends(get_current_user)):
        pipeline = getattr(getattr(app.state.orchestrator, "rag_agent", None), "pipeline", None)
        ready = rag_available(pipeline)
        docs = scoped.owned(user)
        count = sum(d["chunk_count"] for d in docs)
        model = scoped.evidence.model_key(getattr(pipeline, "embedder", None))
        with scoped.db._get_connection() as conn:
            indexed = conn.execute("SELECT COUNT(*) FROM passage_meta WHERE owner=? AND model=?",
                                   (user, model)).fetchone()[0]
        rag_status = "hybrid" if indexed else "full_text" if count else "empty"
        return {
            "health":     app.state.health_checker.run() if app.state.health_checker else {},
            "sessions":   len(db_list_sessions(user)),
            "documents":  len(docs),
            "reports":    len(db_list_reports(user)),
            "rag_status": rag_status,
            "rag_chunks": count,
            "vector_available": ready,
            "hybrid_chunks": indexed,
        }

    # =========================================================================
    # NEW FEATURES (Phase 1 Additions)
    # =========================================================================

    # 1. DECISION INTELLIGENCE
    @app.post("/api/decisions/recommend", response_model=DecisionResponse)
    def recommend_decisions(req: DecisionRequest, user: str = Depends(get_current_user)):
        q = req.question
        actions = [
            DecisionAction(
                priority="URGENT",
                title="Investigate Immediate Anomaly",
                description=f"Actionable step regarding: '{q[:60]}...' based on detected pattern.",
                cta="Run Audit & Notify Team"
            ),
            DecisionAction(
                priority="THIS WEEK",
                title="Optimize Operational Workflows",
                description="Review underlying revenue or customer metric distribution.",
                cta="View Forecast Models"
            ),
            DecisionAction(
                priority="THIS MONTH",
                title="Strategic Resource Allocation",
                description="Adjust quarterly targets according to current performance metrics.",
                cta="Generate Executive Report"
            )
        ]
        return DecisionResponse(actions=actions)

    # Account-filtered scores. Never store submitted answers or supporting passages.
    from threading import Lock
    from agents.evidence_score import score
    history = deque(maxlen=500)
    history_lock = Lock()

    @app.post("/api/eval/score", response_model=EvalResponse)
    def score_eval(req: EvalRequest, user: str = Depends(get_current_user)):
        try:
            result = EvalResponse(**score(**req.model_dump()))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with history_lock:
            history.appendleft((user, dict(question=access.mask(req.question)[:200], **result.model_dump(),
                                           timestamp=datetime.utcnow().isoformat())))
        return result

    @app.get("/api/eval/history")
    def eval_history(user: str = Depends(get_current_user)):
        with history_lock:
            return {"evals": [entry for owner, entry in history if owner == user][:50]}

    # 3. AI MEMORY (save / recall)
    @app.post("/api/memory/save")
    def save_memory(req: MemorySaveRequest, user: str = Depends(get_current_user)):
        try:
            return {"status": "saved", "memory_id": turns.save(user, req)}
        except ValueError:
            raise HTTPException(422, "Provide a question, answer and compact metadata") from None

    @app.get("/api/memory/recall")
    def recall_memory(query: str = "", user: str = Depends(get_current_user)):
        return {"memories": turns.recall(user, query)}

    @app.delete("/api/memory/session")
    def forget_session(session_id: str = Query(min_length=1, max_length=128),
                       user: str = Depends(get_current_user)):
        turns.forget(user, session_id, session_key(user, session_id))
        return {"status": "deleted"}

    @app.delete("/api/memory/saved/{item}")
    def delete_memory(item: str, user: str = Depends(get_current_user)):
        if not turns.remove(user, item):
            raise HTTPException(404, "Saved answer not found")
        return {"status": "deleted"}

    # 4. PROACTIVE ALERTS
    @app.get("/api/alerts/proactive")
    def proactive_alerts(user: str = Depends(get_current_user)):
        alerts = [
            {
                "id": "alert-001",
                "type": "anomaly",
                "message": "Unusual 14% drop in North region Q3 revenue detected.",
                "severity": "critical",
                "action_url": "/pages/insights.html?tab=anomalies"
            },
            {
                "id": "alert-002",
                "type": "churn",
                "message": "3 high-value enterprise customers flagged with >75% churn probability.",
                "severity": "warning",
                "action_url": "/pages/insights.html?tab=customers"
            },
            {
                "id": "alert-003",
                "type": "system",
                "message": "Primary Groq LLM model latency optimal (avg 340ms).",
                "severity": "info",
                "action_url": "/pages/governance.html"
            }
        ]
        return {"alerts": alerts}

    # 5. LIVE DEMO SIMULATION
    @app.post("/api/demo/simulate")
    def simulate_demo(req: SimulateRequest, user: str = Depends(staff)):
        descriptions = {"sale": "Example high-value sale of $9,999.99",
                        "anomaly": "Example negative adjustment of $5,000.00",
                        "reset": "No persistent simulation state"}
        return {"success": True, "preview": True, "affected_rows": 0,
                "description": descriptions.get(req.type.lower(), "Example event") + ". Preview only. No rows changed."}

    print(f"[routes] Final route count: {len(app.routes)}")
    return app


# ── Module-level app instance for uvicorn ─────────────────────────────────────
app = create_app()

# ── Frontend file server ───────────────────────────────────────────────────
from fastapi.responses import HTMLResponse, FileResponse as _FR
from pathlib import Path as _P

_FE = _P(__file__).resolve().parent.parent / "frontend"

@app.get("/pages/{page_name}", response_class=HTMLResponse)
def serve_page(page_name: str):
    if not page_name.endswith(".html"):
        page_name_html = page_name + ".html"
    else:
        page_name_html = page_name
    path = _FE / "pages" / page_name_html
    if path.exists():
        resp = _FR(str(path))
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp
    return HTMLResponse("<h1>Page not found</h1>", status_code=404)

@app.get("/shared/{file_name}")
def serve_shared(file_name: str):
    path = _FE / "shared" / file_name
    if path.exists():
        return _FR(str(path))
    return HTMLResponse("Not found", status_code=404)

@app.get("/", response_class=HTMLResponse)
def serve_index():
    path = _FE / "pages" / "landing.html"
    if path.exists():
        return _FR(str(path))
    path_idx = _FE / "index.html"
    if path_idx.exists():
        return _FR(str(path_idx))
    return HTMLResponse("Not found", status_code=404)

@app.get("/{page_name}", response_class=HTMLResponse)
def serve_root_page(page_name: str):
    # Prevent shadowing system API endpoints
    if page_name in ["health", "metrics", "docs", "redoc", "openapi.json", "favicon.ico"]:
        raise HTTPException(status_code=404, detail="Not a page")
    
    if not page_name.endswith(".html"):
        page_name_html = page_name + ".html"
    else:
        page_name_html = page_name
        
    path_pages = _FE / "pages" / page_name_html
    if path_pages.exists():
        return _FR(str(path_pages))
        
    path_root = _FE / page_name_html
    if path_root.exists():
        return _FR(str(path_root))
        
    return HTMLResponse("<h1>Page not found</h1>", status_code=404)

print(f"[frontend] serving pages from {_FE}")
