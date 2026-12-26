"""Local readiness probes. Do not contact a provider or run a paid inference."""
import json
import logging
import sqlite3
import time
from contextlib import closing
from tempfile import TemporaryFile
from uuid import uuid4

from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from database import system_db
from monitoring.metrics import API_REQUEST_TOTAL

log = logging.getLogger("uvicorn.error")


def event(name, level=logging.INFO, **fields):
    log.log(level, json.dumps({"event": name, **fields}, separators=(",", ":")))


def prepare_database(config):
    """Initialize only the managed sample path. Never seed or reset on startup."""
    from database.models import Base
    from database.session import get_engine

    path = config.business_path
    if path != config.root_dir / "sample_data" / "business.sqlite3":
        if not path.is_file():
            raise FileNotFoundError("Configured SQLite database must already exist")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = get_engine(config.SQLITE_URL)
    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()


def rag_available(pipeline):
    try:
        # Chroma's lazy default may still need a model download. Be conservative.
        return (pipeline.embedder.provider in {"sentence-transformers", "transformers"}
                and pipeline.store.collection is not None
                and pipeline.store.collection.count() >= 0)
    except Exception:
        return False


class LocalChecks:
    def __init__(self, connector, directories, pipeline):
        self.connector = connector
        self.directories = directories
        self.pipeline = pipeline

    def run(self):
        checks = dict(api=True, database=False, business_data=False,
                      system_db=False, storage=False, rag=rag_available(self.pipeline))
        try:
            rows = self.connector.execute(
                "SELECT s.sale_date, s.quantity, s.revenue, r.name, c.id, p.id "
                "FROM sales s LEFT JOIN regions r ON s.region_id=r.id "
                "LEFT JOIN customers c ON s.customer_id=c.id "
                "LEFT JOIN products p ON s.product_id=p.id LIMIT 1")
            checks.update(database=True, business_data=bool(rows))
        except Exception:
            pass
        try:
            uri = system_db.DB_PATH.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
                for table in ("users", "sessions", "documents", "reports"):
                    db.execute(f"SELECT 1 FROM {table} LIMIT 0")
            checks["system_db"] = True
        except sqlite3.Error:
            pass
        try:
            for folder in self.directories:
                with TemporaryFile(dir=folder) as handle:
                    handle.write(b"ok")
                    handle.flush()
            checks["storage"] = True
        except OSError:
            pass
        return checks


def snapshot(state):
    try:
        checks = dict(state.health_checker.run()) if state.health_checker else {}
    except Exception as exc:
        event("health_probe_failed", logging.WARNING, error=type(exc).__name__)
        checks = {}
    checks["orchestrator"] = state.orchestrator is not None
    required = ("database", "storage", "system_db", "orchestrator")
    if not all(checks.get(k) for k in required):
        return "unavailable", checks
    return ("ok" if checks.get("business_data") and checks.get("rag") else "degraded"), checks


class AccessLogPrivacy(logging.Filter):
    """Drop query strings (including streaming questions) from Uvicorn access events."""
    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, path, version, status = record.args
            record.args = (client, method, str(path).partition("?")[0], version, status)
        return True


def install_handlers(app, limiter, auth_limiter):
    access_log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, AccessLogPrivacy) for f in access_log.filters):
        access_log.addFilter(AccessLogPrivacy())
    from fastapi.exceptions import RequestValidationError
    import hashlib

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request fields"}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        detail = exc.detail
        if exc.status_code >= 500:
            detail = "Service unavailable" if exc.status_code == 503 else "Request failed"
        return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)

    @app.middleware("http")
    async def track(request, call_next):
        request_id = uuid4().hex
        started = time.monotonic()
        client = request.client.host if request.client else "unknown"
        try:
            path = request.url.path.rstrip("/")
            auth = path in {"/auth/login", "/auth/register", "/api/auth/login", "/api/auth/register"}
            if (auth and not auth_limiter.check(client)) or (
                    path.startswith(("/api", "/auth", "/metrics")) and not limiter.check(client)):
                response = JSONResponse({"detail": "Rate limit exceeded"}, status_code=429,
                                        headers={"Retry-After": "60"})
            else:
                response = await call_next(request)
        except Exception as exc:
            event("request_failed", logging.ERROR, request_id=request_id, error=type(exc).__name__)
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith(("/api", "/auth", "/metrics")):
            response.headers["Cache-Control"] = "no-store"
        actor = getattr(request.state, "actor", None)
        actor_id = hashlib.sha256(actor.encode()).hexdigest()[:16] if actor else None
        route = getattr(request.scope.get("route"), "path", "unmatched")
        API_REQUEST_TOTAL.labels(endpoint=route, method=request.method).inc()
        event("request", logging.WARNING if response.status_code >= 500 else logging.INFO,
              request_id=request_id, route=route, method=request.method,
              actor_id=actor_id, role=getattr(request.state, "role", None),
              status=response.status_code, duration_ms=round((time.monotonic()-started)*1000, 2))
        return response
