"""
api/routes/mcp_routes.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 9 — MCP (Model Context Protocol) Tool routes.

Endpoints:
  GET  /api/mcp/tools     → List all registered tools + schemas
  POST /api/mcp/execute   → Execute a tool by name with arguments
  POST /api/mcp/register  → Register a custom metadata-only tool

Registry: MCPToolRegistry module-level singleton.
Pre-registered tools (always available):
  calculator_tool  — safe AST arithmetic (pure Python, no deps)
  file_tool        — read text files from project root
  sql_tool         — read-only SQL queries against business.sqlite3

Auth: Bearer token (Header-based, same pattern as all previous routes)
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["MCP Tools"])

# ─────────────────────────────────────────────────────────────────────────────
# Database path (for SQLTool)
# ─────────────────────────────────────────────────────────────────────────────
from config.settings import settings as _runtime_settings
_DB_PATH = _runtime_settings.business_path

# ─────────────────────────────────────────────────────────────────────────────
# Module-level registry singleton
# ─────────────────────────────────────────────────────────────────────────────
_REGISTRY: Optional[Any] = None

# Execution history (last 50 calls)
from collections import deque
_EXEC_HISTORY: deque = deque(maxlen=50)


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency (identical pattern to all previous routes)
# ─────────────────────────────────────────────────────────────────────────────
def _require_auth(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1]
    username = decode_token(token)
    if not username:
        raise HTTPException(
            status_code=401,
            detail="invalid or expired token",
        )
    return username


# ─────────────────────────────────────────────────────────────────────────────
# Lightweight SQLite connector for SQLTool
# ─────────────────────────────────────────────────────────────────────────────
class _SQLiteConnector:
    def __init__(self, db_path: Path) -> None:
        self._path = str(db_path)

    def execute(self, sql: str) -> List[Dict[str, Any]]:
        with sqlite3.connect(self._path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.execute(sql)
            return [dict(row) for row in cur.fetchall()]


class _BasicSQLSafety:
    """Minimal SQL safety check — read-only SELECT/WITH only."""

    def validate(self, sql: str):
        import re
        sql_clean = sql.strip().rstrip(";")
        forbidden = re.compile(
            r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|merge)\b",
            re.IGNORECASE,
        )
        safe_start = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)

        class _Result:
            def __init__(self, ok, reason="", sanitized_sql=""):
                self.ok = ok
                self.reason = reason
                self.sanitized_sql = sanitized_sql

        if forbidden.search(sql_clean):
            return _Result(False, "contains forbidden write/DDL keyword")
        if not safe_start.match(sql_clean):
            return _Result(False, "does not start with SELECT or WITH")
        return _Result(True, sanitized_sql=sql_clean)


# ─────────────────────────────────────────────────────────────────────────────
# Registry builder
# ─────────────────────────────────────────────────────────────────────────────
def _get_registry() -> Any:
    global _REGISTRY
    if _REGISTRY is not None:
        return _REGISTRY

    try:
        from tools.mcp_server import MCPToolRegistry
        from tools.tools import CalculatorTool, FileTool, SQLTool
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"MCP tools module unavailable: {exc}",
        )

    registry = MCPToolRegistry()

    # ── Always available ─────────────────────────────────────────────────────
    registry.register(CalculatorTool())
    registry.register(FileTool(root=str(Path(".").resolve())))

    # ── SQL tool (only if DB exists) ─────────────────────────────────────────
    if _DB_PATH.exists():
        connector = _SQLiteConnector(_DB_PATH)
        safety    = _BasicSQLSafety()
        registry.register(SQLTool(connector=connector, safety=safety))

    _REGISTRY = registry
    return _REGISTRY


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class ExecuteRequest(BaseModel):
    tool_name: str = Field(
        description="Name of the tool to execute.",
        examples=["calculator_tool"],
    )
    arguments: Dict[str, Any] = Field(
        description="Keyword arguments to pass to tool.run(**arguments).",
        examples=[{"expression": "2 ** 10 + 42"}],
    )


class RegisterRequest(BaseModel):
    name: str = Field(
        description="Unique tool name (snake_case).",
        min_length=1,
        max_length=80,
        examples=["my_custom_tool"],
    )
    description: str = Field(
        description="Human-readable description of what the tool does.",
        min_length=1,
        max_length=500,
        examples=["Fetches live FX rates from an external API."],
    )
    parameters: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional JSON-schema-style parameter spec for documentation.",
        examples=[{"query": {"type": "string", "description": "Search query"}}],
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class ToolSchema(BaseModel):
    name: str
    description: str
    parameters: Optional[Dict[str, Any]] = None


class ToolsResponse(BaseModel):
    total_tools: int
    tools: List[ToolSchema]


class ExecuteResponse(BaseModel):
    tool_name: str
    arguments: Dict[str, Any]
    result: Any
    success: bool
    error: Optional[str] = None
    duration_ms: float
    timestamp: str


class RegisterResponse(BaseModel):
    name: str
    description: str
    parameters: Optional[Dict[str, Any]]
    total_tools_after: int
    message: str


class HistoryEntry(BaseModel):
    call_id: int
    tool_name: str
    success: bool
    duration_ms: float
    timestamp: str
    requested_by: str
    error: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/tools",
    response_model=ToolsResponse,
    summary="List MCP Tools",
    description=(
        "List all tools registered in the MCP tool registry.\n\n"
        "**Pre-registered tools:**\n"
        "- `calculator_tool` — safe AST arithmetic (always available)\n"
        "- `file_tool` — read text files from project root (always available)\n"
        "- `sql_tool` — read-only SQL against business.sqlite3 (when DB present)\n\n"
        "Custom tools added via POST /api/mcp/register also appear here."
    ),
)
def list_tools(
    _user: str = Depends(_require_auth),
) -> ToolsResponse:
    registry = _get_registry()
    schemas = registry.list_tools()

    tools = [
        ToolSchema(
            name=s["name"],
            description=s["description"],
            parameters=s.get("parameters"),
        )
        for s in schemas
    ]

    return ToolsResponse(
        total_tools=len(tools),
        tools=tools,
    )


@router.post(
    "/execute",
    response_model=ExecuteResponse,
    summary="Execute MCP Tool",
    description=(
        "Execute a registered tool by name with the given arguments.\n\n"
        "**calculator_tool** — `{\"expression\": \"2**10 + 42\"}`\n\n"
        "**file_tool** — `{\"path\": \"README.md\"}`\n\n"
        "**sql_tool** — `{\"sql\": \"SELECT COUNT(*) FROM sales\"}`\n\n"
        "Results and timing are appended to the execution history "
        "(GET /api/mcp/history)."
    ),
)
def execute_tool(
    body: ExecuteRequest,
    _user: str = Depends(_require_auth),
) -> ExecuteResponse:
    registry = _get_registry()

    # Check tool exists
    available = {s["name"] for s in registry.list_tools()}
    if body.tool_name not in available:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Tool '{body.tool_name}' not found. "
                f"Available: {sorted(available)}"
            ),
        )

    # Execute with timing
    start = time.perf_counter()
    timestamp = datetime.now(timezone.utc).isoformat()
    error: Optional[str] = None
    result: Any = None
    success = False

    try:
        result = registry.call_tool(body.tool_name, body.arguments)
        # Detect tool-level errors (tools return {"error": ...} dicts)
        if isinstance(result, dict) and "error" in result:
            error = result["error"]
            success = False
        else:
            success = True
    except KeyError as exc:
        error = f"Tool not found: {exc}"
        success = False
    except Exception as exc:
        error = str(exc)
        success = False

    duration_ms = round((time.perf_counter() - start) * 1000, 3)

    # Record history
    call_id = len(_EXEC_HISTORY) + 1
    _EXEC_HISTORY.append({
        "call_id":      call_id,
        "tool_name":    body.tool_name,
        "success":      success,
        "duration_ms":  duration_ms,
        "timestamp":    timestamp,
        "requested_by": _user,
        "error":        error,
    })

    return ExecuteResponse(
        tool_name=body.tool_name,
        arguments=body.arguments,
        result=result,
        success=success,
        error=error,
        duration_ms=duration_ms,
        timestamp=timestamp,
    )


@router.post(
    "/register",
    response_model=RegisterResponse,
    summary="Register Custom Tool",
    description=(
        "Register a custom metadata-only tool in the registry.\n\n"
        "This adds the tool's name and description to the registry so it "
        "appears in GET /api/mcp/tools and agents can discover it.\n\n"
        "**Note:** Metadata-only tools cannot be executed via POST /api/mcp/execute "
        "(they have no implementation). This endpoint is for documentation and "
        "agent discovery purposes.\n\n"
        "To register an executable tool, add it programmatically via the "
        "MCPToolRegistry in code."
    ),
)
def register_tool(
    body: RegisterRequest,
    _user: str = Depends(_require_auth),
) -> RegisterResponse:
    registry = _get_registry()

    try:
        from tools.tools import Tool
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Tools module unavailable: {exc}",
        )

    # Check for name collision
    existing = {s["name"] for s in registry.list_tools()}
    if body.name in existing:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Tool '{body.name}' is already registered. "
                "Use a different name or restart the server to reset the registry."
            ),
        )

    # Create a metadata-only tool subclass
    params = body.parameters

    class _MetadataTool(Tool):
        name        = body.name
        description = body.description

        def run(self, **kwargs: Any) -> Dict[str, Any]:
            return {
                "note": "This is a metadata-only tool registered via API. "
                        "No implementation is attached.",
                "tool": self.name,
                "arguments_received": kwargs,
            }

        def schema(self) -> Dict[str, Any]:
            s = super().schema()
            if params:
                s["parameters"] = params
            return s

    registry.register(_MetadataTool())
    total_after = len(registry.list_tools())

    return RegisterResponse(
        name=body.name,
        description=body.description,
        parameters=body.parameters,
        total_tools_after=total_after,
        message=(
            f"Tool '{body.name}' registered successfully. "
            "It will appear in GET /api/mcp/tools and agent discovery."
        ),
    )


@router.get(
    "/history",
    summary="Tool Execution History",
    description=(
        "Return the last N tool execution records (in-memory, max 50, "
        "cleared on server restart).\n\n"
        "Each entry includes tool name, success/failure, duration, "
        "timestamp, and requesting user."
    ),
)
def execution_history(
    limit: int = 20,
    _user: str = Depends(_require_auth),
) -> Dict[str, Any]:
    entries = list(_EXEC_HISTORY)[-limit:]
    return {
        "total_stored": len(_EXEC_HISTORY),
        "returned":     len(entries),
        "entries":      entries,
    }

