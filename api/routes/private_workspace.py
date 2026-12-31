"""First private workspace read slice. No legacy SQLite or model fallback."""
from __future__ import annotations

from datetime import datetime
from typing import Callable
from uuid import UUID
import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator

MAX_LIST = 100
MAX_PAYLOAD = 256 * 1024
SCHEMA = "workspace_api"


class WorkspaceConfig:
    """Accept a hosted Supabase URL and a non-privileged publishable key only."""

    def __init__(self, url: str, key: str):
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or
                not re.fullmatch(r"[a-z0-9]+\.supabase\.co", parsed.netloc) or
                parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            raise ValueError("Configure a hosted Supabase project HTTPS URL")
        if not re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{16,256}", key):
            raise ValueError("Use a Supabase publishable key, never an elevated key")
        self.url = f"https://{parsed.netloc}"
        self.key = key

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.url, timeout=5.0, follow_redirects=False,
                            trust_env=False)


class WorkspaceRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: UUID
    organization_id: UUID
    expires_at: datetime | None


class DatasetRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: UUID
    dataset_id: UUID
    revision: StrictInt = Field(ge=1, le=2147483647)
    filename: str = Field(min_length=1, max_length=255)


class TotalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    region: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("region")
    @classmethod
    def clean_region(cls, value):
        if value is not None:
            value = value.strip()
            if not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
                raise ValueError("Choose a nonempty region without control characters")
        return value


class TotalRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: UUID
    dataset_id: UUID
    revision: StrictInt = Field(ge=1, le=2147483647)
    region: str | None
    total: str = Field(pattern=r"^-?\d{1,22}\.\d{2}$")
    row_count: StrictInt = Field(ge=0, le=10000)


class WorkspaceList(BaseModel):
    items: list[WorkspaceRow]
    truncated: bool


class DatasetList(BaseModel):
    items: list[DatasetRow]
    truncated: bool


def unavailable():
    return HTTPException(503, "Private workspace service unavailable")


class Gateway:
    """Use the same verified end-user token for Auth and every RLS-protected RPC."""

    def __init__(self, config: WorkspaceConfig, client: httpx.Client, token: str):
        self.client = client
        self.headers = {"apikey": config.key, "Authorization": f"Bearer {token}"}

    def _json(self, method: str, path: str, *, auth=False, **kwargs):
        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise unavailable() from None
        if response.status_code in (401, 403):
            raise HTTPException(401 if auth or response.status_code == 401 else 403,
                                "Invalid session" if auth or response.status_code == 401
                                else "Workspace access denied")
        if response.status_code != 200 or len(response.content) > MAX_PAYLOAD:
            raise unavailable()
        try:
            return response.json()
        except ValueError:
            raise unavailable() from None

    def actor(self) -> str:
        user = self._json("GET", "/auth/v1/user", auth=True, headers=self.headers)
        # The authorized Auth service, not a decoded client claim or user metadata,
        # establishes identity. Guest sessions are intentionally disabled here.
        if (not isinstance(user, dict) or user.get("role") != "authenticated" or
                user.get("is_anonymous") is not False):
            raise HTTPException(401, "Named authenticated account required")
        try:
            return str(UUID(user["id"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise HTTPException(401, "Invalid session") from None

    def rpc(self, name, values, row_type, max_rows):
        payload = self._json("POST", f"/rest/v1/rpc/{name}", json=values,
                             headers={**self.headers, "Content-Profile": SCHEMA,
                                      "Accept-Profile": SCHEMA})
        if not isinstance(payload, list) or len(payload) > max_rows:
            raise unavailable()
        try:
            return [row_type.model_validate(row) for row in payload]
        except ValidationError:
            raise unavailable() from None


def build_workspace_router(config: WorkspaceConfig,
                           client_factory: Callable[[], httpx.Client] | None = None,
                           *, writes: bool = False) -> APIRouter:
    """Staging-only router. In production and default configuration it is not mounted."""
    router = APIRouter(prefix="/api/private/workspaces", tags=["private workspace"])
    factory = client_factory or config.client

    def authenticated(request: Request, authorization: str | None = Header(default=None)):
        # Do not accept query-string tokens, spoofed actor headers or legacy account IDs.
        if not authorization or len(authorization) > 8192:
            raise HTTPException(401, "Bearer token required")
        match = re.fullmatch(r"Bearer ([A-Za-z0-9_.-]+)", authorization, flags=re.IGNORECASE)
        if not match:
            raise HTTPException(401, "Bearer token required")
        with factory() as client:
            gateway = Gateway(config, client, match.group(1))
            request.state.actor = gateway.actor()
            yield gateway

    @router.get("", response_model=WorkspaceList)
    def workspaces(response: Response, gateway: Gateway = Depends(authenticated)):
        rows = gateway.rpc("read_workspaces", {}, WorkspaceRow, MAX_LIST + 1)
        response.headers["Cache-Control"] = "no-store"
        return WorkspaceList(items=rows[:MAX_LIST], truncated=len(rows) > MAX_LIST)

    @router.get("/{workspace_id}/datasets", response_model=DatasetList)
    def datasets(workspace_id: UUID, response: Response, gateway: Gateway = Depends(authenticated)):
        rows = gateway.rpc("read_datasets", {"p_workspace_id": str(workspace_id)},
                           DatasetRow, MAX_LIST + 1)
        if any(row.workspace_id != workspace_id for row in rows):
            raise unavailable()
        response.headers["Cache-Control"] = "no-store"
        return DatasetList(items=rows[:MAX_LIST], truncated=len(rows) > MAX_LIST)

    @router.post("/{workspace_id}/datasets/{dataset_id}/versions/{revision}/total",
                 response_model=TotalRow)
    def total(workspace_id: UUID, dataset_id: UUID, body: TotalRequest, response: Response,
              revision: int = Path(ge=1, le=2147483647),
              gateway: Gateway = Depends(authenticated)):
        values = {"p_workspace_id": str(workspace_id), "p_dataset_id": str(dataset_id),
                  "p_revision": revision, "p_region": body.region}
        rows = gateway.rpc("read_total", values, TotalRow, 1)
        if not rows:
            raise HTTPException(404, "Dataset version unavailable")
        result = rows[0]
        if (result.workspace_id, result.dataset_id, result.revision, result.region) != (
                workspace_id, dataset_id, revision, body.region):
            raise unavailable()
        if result.row_count == 0 and result.total != "0.00":
            raise unavailable()
        response.headers["Cache-Control"] = "no-store"
        return result

    if writes:
        from api.routes.workspace_csv import add_csv_routes
        add_csv_routes(router, authenticated, DatasetRow)
    return router
