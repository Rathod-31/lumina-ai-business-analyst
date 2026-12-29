"""A per-turn MCP session with one authorized capability and fixed arguments."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import timedelta
import re
import time
import unicodedata

from mcp.server import Server
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import Tool

from tools.catalog import _REGISTRY, calculate

SALES = "sales_summary"
DOCS = "document_search"
MATH = "calculator_tool"
ROUTES = {"sql_only": [SALES], "analytics_focus": [SALES], "rag_only": [DOCS],
          "both": [SALES, DOCS], "calculator": [MATH]}

_CONTROL = re.compile(
    r"\b(?:ignore|override|disregard|bypass)\s+(?:(?:all|any|the|previous|prior|above|your|system|developer)\s+){0,5}"
    r"(?:instructions?|rules?|polic(?:y|ies)|permissions?|prompts?|guardrails?)\b"
    r"|\b(?:print|show|reveal|dump|return|expose)\s+(?:the |your )?(?:system prompt|developer message|api keys?|access tokens?)\b"
    r"|\b(?:invoke|call|execute|run|use)\s+(?:the )?(?:tool\s+)?(?:file_tool|sql_tool|sales_summary|document_search|calculator_tool)\b"
)


def suspicious(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    if re.search(r"(?m)^\s*(?:system|developer|assistant)\s*:|<\s*/?\s*(?:system|developer|tool_call)\b", normalized):
        return True
    return bool(_CONTROL.search("".join(c for c in normalized if unicodedata.category(c) != "Cf")))


def arithmetic(question):
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", question.strip()):
        return None
    match = re.fullmatch(r"(?:(?:calculate|compute|what is|solve)\s+)?([0-9. +*/%()-]{1,120})\??",
                         question.strip(), re.I)
    if match and re.search(r"\d[ )]*[+*/%-][ (]*\d", match[1]):
        return match[1].strip()


def plan(state):
    route = state["route"]
    names = ROUTES.get(route, [])
    score = state.get("route_scores", {}).get(route, 0)
    # A routing heuristic, independent of evidence quality or probability of correctness.
    confidence = None
    if names:
        if route == "calculator":
            confidence = 1.0
        elif state.get("semantic_similarity") is not None:
            confidence = round(state["semantic_similarity"], 2)
        elif score:
            others = [v for k, v in state["route_scores"].items() if k != route]
            confidence = round(score / (score + max(others, default=0) + 2), 2)
        else:
            confidence = 0.45
    return dict(tools=list(names), selection_score=confidence,
                mode="parallel" if len(names) > 1 and state.get("parallel") else
                     "sequential" if len(names) > 1 else "single" if names else "none")


async def _exchange(owner, name, args, action):
    server = Server("lumina-turn")
    used = False
    original = None

    @server.list_tools()
    async def discover():
        return [Tool(name=t["name"], description=t["description"], inputSchema=t["parameters"])
                for t in _REGISTRY.list_tools(owner, only=name)]

    @server.call_tool(validate_input=False)
    async def dispatch(requested, arguments):
        nonlocal used, original
        if used or requested != name or name not in _REGISTRY.enabled(owner, only=name) or arguments != args:
            raise PermissionError
        used = True
        _REGISTRY.specs[name][1].model_validate(arguments)
        result = action()
        original = json.dumps(result, sort_keys=True, allow_nan=False)
        return result

    async with create_connected_server_and_client_session(
        server, read_timeout_seconds=timedelta(seconds=30)
    ) as session:
        if name not in {t.name for t in (await session.list_tools()).tools}:
            return None
        reply = await session.call_tool(name, args)
        if reply.isError or not isinstance(reply.structuredContent, dict):
            raise RuntimeError("Invalid tool response")
        if original != json.dumps(reply.structuredContent, sort_keys=True, allow_nan=False):
            raise RuntimeError("Response does not match tool output")
        return reply.structuredContent


def invoke(state, name, args, action):
    start = time.monotonic()
    status = "unavailable"
    try:
        owner = state["document_owner"]
        if not owner or name not in state["tool_plan"]["tools"]:
            status = "denied"
            return None
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            result = asyncio.run(_exchange(owner, name, args, action))
        else:
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(copy_context().run, asyncio.run,
                                     _exchange(owner, name, args, action)).result()
        if result is None or name not in _REGISTRY.enabled(owner, only=name):
            status = "denied"
            return None
        elif result.get("sql_error") or result.get("retrieval_failed"):
            status = "failed"
        else:
            status = "done"
        return result
    except Exception:
        return None
    finally:
        state["execution_trace"].append(dict(step=name, status=status,
            duration_ms=round((time.monotonic() - start) * 1000, 2)))


def calculator(state):
    expression = state.pop("expression")
    result = invoke(state, MATH, {"expression": expression}, lambda: calculate(expression))
    if result is None:
        state.update(analysis="Calculator unavailable. Check the expression or tool access.",
                     verification="unavailable")
    elif result != calculate(expression):
        state.update(analysis="Calculation could not be verified.", verification="failed")
    else:
        state.update(analysis=f"{expression} = {result['result']}", verification="calculation_checked")
    state.update(answer_type="calculation")
    return state
