"""Authenticated read tools shared by the HTTP API and local MCP adapter."""
import time
from collections import deque
from datetime import datetime, timezone
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from tools.catalog import Execute, _REGISTRY, calculate

router = APIRouter(tags=["MCP Tools"])
_history = deque(maxlen=500)
_lock = Lock()


def current_user(request: Request):
    from api.main import get_current_user
    return get_current_user(request, request.headers.get("authorization"))


@router.get("/tools")
def discover(user: str = Depends(current_user)):
    tools = _REGISTRY.list_tools(user)
    return dict(total_tools=len(tools), tools=tools)


@router.post("/register")
def register(user: str = Depends(current_user)):
    raise HTTPException(403, "Only server-configured tools are available")


@router.post("/execute")
def execute(body: Execute, request: Request, user: str = Depends(current_user)):
    start = time.monotonic()
    name = body.tool_name
    record = dict(tool_name=name if name in _REGISTRY.specs else "unknown",
                  timestamp=datetime.now(timezone.utc).isoformat(), success=False, retries=0)
    try:
        if name not in _REGISTRY.enabled(user):
            raise PermissionError
        _, schema, route = _REGISTRY.specs[name]
        args = schema.model_validate(body.arguments)
        if route:
            result = request.app.state.orchestrator.read_tool(args.question, user, route)
            record["retries"] = result["retries"]
        else:
            result = calculate(args.expression)
        record["success"] = True
    except PermissionError:
        raise HTTPException(403, "Tool or question not permitted") from None
    except (ValueError, ArithmeticError):
        raise HTTPException(422, "Invalid arguments or unsupported question") from None
    except Exception as error:
        record["retries"] = getattr(error, "tool_retries", 0)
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
