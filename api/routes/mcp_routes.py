"""Authenticated read tools shared by the HTTP API and local MCP adapter."""
import sqlite3
import time
from collections import deque
from contextlib import nullcontext
from datetime import datetime, timezone
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from database import read_budget
from tools.catalog import Execute, _REGISTRY, calculate

router = APIRouter(tags=["MCP Tools"])
_history = deque(maxlen=500)
_lock = Lock()
# Leave transport headroom under the stdio adapter's 20-second HTTP timeout.
_SALES_SECONDS = 15


def current_user(request: Request):
    from api.main import get_current_user
    return get_current_user(request, request.headers.get("authorization"))


@router.get("/tools")
def discover(user: str = Depends(current_user)):
    try:
        tools = _REGISTRY.list_tools(user)
    except sqlite3.Error:
        raise HTTPException(503, "Tool discovery unavailable") from None
    return dict(total_tools=len(tools), tools=tools)


@router.post("/register")
def register(user: str = Depends(current_user)):
    raise HTTPException(403, "Only server-configured tools are available")


def _counts(record, statuses):
    if statuses:
        record.update(tasks_total=len(statuses), tasks_checked=statuses.count("evidence_checked"),
                      tasks_timed_out=statuses.count("timeout"))


@router.post("/execute")
def execute(body: Execute, request: Request, user: str = Depends(current_user)):
    start = time.monotonic()
    name = body.tool_name
    record = dict(tool_name=name if name in _REGISTRY.specs else "unknown",
                  timestamp=datetime.now(timezone.utc).isoformat(), success=False, retries=0, outcome="unavailable")
    try:
        if name not in _REGISTRY.enabled(user, only=name):
            raise PermissionError
        _, schema, route = _REGISTRY.specs[name]
        args = schema.model_validate(body.arguments)
        if route:
            budget = read_budget.limit(_SALES_SECONDS) if route == "sql_only" else nullcontext()
            with budget:
                try:
                    result = request.app.state.orchestrator.read_tool(args.question, user, route)
                except (PermissionError, ValueError):
                    raise
                except Exception as error:
                    record["retries"] = getattr(error, "tool_retries", 0)
                    if name not in _REGISTRY.enabled(user, only=name):
                        raise PermissionError from None
                    _counts(record, getattr(error, "task_statuses", []))
                    if read_budget.expired():
                        record["outcome"] = "timeout"
                    raise
                record["retries"] = result["retries"]
                if name not in _REGISTRY.enabled(user, only=name):
                    raise PermissionError
                if read_budget.expired() and not result.get("task_results"):
                    record["outcome"] = "timeout"
                    raise TimeoutError
            _counts(record, [t["verification"] for t in result.get("task_results", [])])
        else:
            result = calculate(args.expression)
            if name not in _REGISTRY.enabled(user, only=name):
                raise PermissionError
        record.update(success=True, outcome=result.get("verification", "completed"))
    except PermissionError:
        record["outcome"] = "denied"
        raise HTTPException(403, "Tool or question not permitted") from None
    except (ValueError, ArithmeticError):
        record["outcome"] = "invalid"
        raise HTTPException(422, "Invalid arguments or unsupported question") from None
    except Exception:
        if record["outcome"] == "timeout":
            raise HTTPException(504, "Sales deadline reached") from None
        raise HTTPException(503, "Tool unavailable") from None
    finally:
        record["duration_ms"] = round((time.monotonic() - start) * 1000, 2)
        with _lock:
            _history.append((user, record.copy()))
    return dict(**record, result=result, error=None)


@router.get("/history")
def history(limit: int = Query(20, ge=1, le=50), user: str = Depends(current_user)):
    with _lock:
        entries = [item for owner, item in _history if owner == user]
    return dict(total_stored=len(entries), returned=min(limit, len(entries)), entries=entries[-limit:])
