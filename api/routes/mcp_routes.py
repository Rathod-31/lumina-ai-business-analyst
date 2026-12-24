"""Authenticated read tools shared by the HTTP API and local MCP adapter."""
import math
import os
import re
import time
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from tools.tools import CalculatorTool

router = APIRouter(tags=["MCP Tools"])
_history = deque(maxlen=500)
_lock = Lock()


def current_user(request: Request):
    from api.main import get_current_user
    return get_current_user(request.headers.get("authorization"))


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Calculation(Inputs):
    expression: str = Field(min_length=1, max_length=120, pattern=r"^[0-9. +*/%()-]+$")


class Question(Inputs):
    question: str = Field(min_length=1, max_length=500)


class Execute(Inputs):
    tool_name: str = Field(pattern=r"^[a-z_]{1,48}$")
    arguments: dict[str, Any]


class Catalog:
    specs = {
        "calculator_tool": ("Basic decimal arithmetic without powers.", Calculation, None),
        "sales_summary": ("Aggregate sales using a business question, e.g. revenue by region.", Question, "sql_only"),
        "document_search": ("Find cited passages in your own uploaded documents.", Question, "rag_only"),
    }

    def enabled(self, user=None):
        names = os.getenv("LUMINA_MCP_TOOLS")
        allowed = set(self.specs)
        if names is not None:
            allowed.intersection_update(n.strip() for n in names.split(","))
        sales_users = os.getenv("LUMINA_MCP_SALES_USERS")
        if sales_users is not None and user is not None and user not in {
            u.strip() for u in sales_users.split(",") if u.strip()
        }:
            allowed.discard("sales_summary")
        return allowed

    def list_tools(self, user=None):
        enabled = self.enabled(user)
        return [dict(name=name, description=desc, parameters=model.model_json_schema())
                for name, (desc, model, _) in self.specs.items() if name in enabled]


_REGISTRY = Catalog()


@router.get("/tools")
def discover(user: str = Depends(current_user)):
    tools = _REGISTRY.list_tools(user)
    return dict(total_tools=len(tools), tools=tools)


@router.post("/register")
def register(user: str = Depends(current_user)):
    raise HTTPException(403, "Only server-configured tools are available")


def calculate(expression):
    if "**" in expression or not re.fullmatch(r"[0-9. +*/%()-]+", expression):
        raise ValueError
    value = CalculatorTool().run(expression=expression).get("result")
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError
    return {"result": value}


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
