"""Request-local accounting for agent completions, without retaining prompts."""
from contextvars import ContextVar
import json
import math
import os
import time

_meter = ContextVar("agent_usage", default=None)


def record(response):
    usage = _meter.get()
    if usage is None:
        return
    usage["model_calls"] += 1
    incoming = getattr(response, "prompt_tokens", 0)
    outgoing = getattr(response, "completion_tokens", 0)
    if not all(type(n) is int and n >= 0 for n in (incoming, outgoing)) or not incoming + outgoing:
        usage.update(tokens_complete=False, estimated_usd=None)
        return
    usage["input_tokens"] += incoming
    usage["output_tokens"] += outgoing
    try:
        rates = json.loads(os.environ.get("LUMINA_RATES_PER_MILLION", "{}"))
        rates_for_model = rates[response.model]
        if not isinstance(rates_for_model, list):
            raise ValueError
        a, b = rates_for_model
        if not all(type(n) in (float, int) and math.isfinite(n) and n >= 0 for n in (a, b)):
            raise ValueError
        if usage["estimated_usd"] is not None:
            estimate = usage["estimated_usd"] + (incoming * a + outgoing * b) / 1_000_000
            usage["estimated_usd"] = estimate if math.isfinite(estimate) else None
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        usage["estimated_usd"] = None


def monitored(workflow, state):
    usage = dict(model_calls=0, input_tokens=0, output_tokens=0, tokens_complete=True, estimated_usd=0.0)
    token = _meter.set(usage)
    start = time.monotonic()
    try:
        result = workflow.invoke(state)
        usage["elapsed_ms"] = round((time.monotonic() - start) * 1000, 2)
        result["usage"] = usage
        return result
    finally:
        _meter.reset(token)
