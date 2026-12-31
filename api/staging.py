"""Serve the exported workspace and its read API together, only in staging."""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.routes.private_workspace import WorkspaceConfig, build_workspace_router


def create_app():
    if os.getenv("APP_ENV") != "staging" or os.getenv("WORKSPACE_READ_ENABLED") != "true":
        raise RuntimeError("Explicit staging access required")
    config = WorkspaceConfig(os.environ["SUPABASE_URL"], os.environ["SUPABASE_PUBLISHABLE_KEY"])
    root = Path(__file__).resolve().parents[1] / "web" / "out"
    return workspace_app(config, root)


def workspace_app(config: WorkspaceConfig, root: Path):
    if not all((root / name).is_file() for name in ("index.html", "private.html")):
        raise RuntimeError("Missing static workspace export")
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.include_router(build_workspace_router(config, writes=True))

    @app.middleware("http")
    async def security(request, call_next):
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Robots-Tag": "noindex, nofollow",
            "Content-Security-Policy": (
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                "object-src 'none'; form-action 'self'; img-src 'self' data: blob:; "
                "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                f"connect-src 'self' {config.url}"
            ),
        })
        return response

    @app.get("/healthz")
    def health():
        return {"status": "ok", "environment": "staging"}

    @app.get("/private")
    def login():
        return FileResponse(root / "private.html")

    @app.get("/")
    def home():
        return FileResponse(root / "index.html")

    app.mount("/_next", StaticFiles(directory=root / "_next"))
    return app
