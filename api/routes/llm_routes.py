from __future__ import annotations
import os
from collections import defaultdict
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from api.security import decode_token

try:
    from config.settings import settings as _settings
except ImportError:
    _settings = None

def _get_key(name: str) -> str:
    if _settings is not None:
        val = getattr(_settings, name, "") or ""
        if val:
            return val
    return os.environ.get(name, "") or ""

def _require_auth(authorization: str = Header(...)) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.split(" ", 1)[1]
    result = decode_token(token)
    if result is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    # decode_token returns a string (username) directly, not a dict
    if isinstance(result, dict):
        return result.get("sub", "unknown")
    return str(result)

_PROVIDER_CATALOG: List[Dict[str, Any]] = [
    {"provider":"groq","model":"llama-3.3-70b-versatile","tier":1,"type":"cloud","env_var":"GROQ_API_KEY","price_in":0.00059,"price_out":0.00079,"description":"Groq LPU - Llama 3.3 70B"},
    {"provider":"groq","model":"llama-3.1-8b-instant","tier":2,"type":"cloud","env_var":"GROQ_API_KEY","price_in":0.00005,"price_out":0.00008,"description":"Groq LPU - Llama 3.1 8B"},
    {"provider":"google","model":"gemini-1.5-pro","tier":3,"type":"cloud","env_var":"GEMINI_API_KEY","price_in":0.00125,"price_out":0.005,"description":"Gemini 1.5 Pro"},
    {"provider":"google","model":"gemini-1.5-flash","tier":4,"type":"cloud","env_var":"GEMINI_API_KEY","price_in":0.000075,"price_out":0.0003,"description":"Gemini 1.5 Flash"},
    {"provider":"ollama","model":"llama3:8b","tier":5,"type":"local","env_var":None,"price_in":0.0,"price_out":0.0,"description":"Ollama local - Llama 3 8B"},
]

class _CostTracker:
    def __init__(self):
        self._tokens: Dict[str, Dict[str, int]] = defaultdict(lambda: {"in": 0, "out": 0})
        self._calls: Dict[str, int] = defaultdict(int)
    def record(self, model, prompt_tokens, completion_tokens):
        self._tokens[model]["in"] += prompt_tokens
        self._tokens[model]["out"] += completion_tokens
        self._calls[model] += 1
    def report(self):
        price_map = {p["model"]: (p["price_in"], p["price_out"]) for p in _PROVIDER_CATALOG}
        rows = []
        for model, tok in self._tokens.items():
            pin, pout = price_map.get(model, (0.0, 0.0))
            cost = tok["in"] / 1000 * pin + tok["out"] / 1000 * pout
            rows.append({"model": model, "calls": self._calls[model], "prompt_tokens": tok["in"], "completion_tokens": tok["out"], "cost_usd": round(cost, 6)})
        return sorted(rows, key=lambda r: r["cost_usd"], reverse=True)

_cost_tracker = _CostTracker()

def _build_chain():
    warnings_out = []
    clients = []
    groq_key = _get_key("GROQ_API_KEY")
    gemini_key = _get_key("GEMINI_API_KEY")
    try:
        from llm.groq_client import GroqClient
        if groq_key:
            clients.append(GroqClient(model="llama-3.3-70b-versatile", api_key=groq_key))
            clients.append(GroqClient(model="llama-3.1-8b-instant", api_key=groq_key))
        else:
            warnings_out.append("GROQ_API_KEY not set - Groq skipped")
    except ImportError as e:
        warnings_out.append(f"GroqClient unavailable: {type(e).__name__}")
    try:
        from llm.gemini_client import GeminiClient
        if gemini_key:
            clients.append(GeminiClient(model="gemini-1.5-pro", api_key=gemini_key))
            clients.append(GeminiClient(model="gemini-1.5-flash", api_key=gemini_key))
        else:
            warnings_out.append("GEMINI_API_KEY not set - Gemini skipped")
    except ImportError as e:
        warnings_out.append(f"GeminiClient unavailable: {type(e).__name__}")
    try:
        from llm.ollama_client import OllamaClient
        clients.append(OllamaClient(model="llama3:8b"))
    except ImportError as e:
        warnings_out.append(f"OllamaClient unavailable: {type(e).__name__}")
    return clients, warnings_out

def _key_status():
    return {
        "GROQ_API_KEY": bool(_get_key("GROQ_API_KEY")),
        "GEMINI_API_KEY": bool(_get_key("GEMINI_API_KEY")),
        "OLLAMA": True,
    }

router = APIRouter(prefix="", tags=["LLM"])

class ProviderItem(BaseModel):
    model_config = {"protected_namespaces": ()}
    provider: str
    model: str
    tier: int
    type: str
    configured: bool
    env_var: Optional[str]
    price_in_per_1k: float
    price_out_per_1k: float
    description: str

class ProvidersResponse(BaseModel):
    total_providers: int
    configured_count: int
    key_status: Dict[str, bool]
    providers: List[ProviderItem]
    warnings: List[str]

class ChatRequest(BaseModel):
    model_config = {"protected_namespaces": ()}
    question: str = Field(..., min_length=1, max_length=8000)
    session_id: str = Field(default="default")
    system_prompt: Optional[str] = None
    model_hint: Optional[str] = None

class ChatResponse(BaseModel):
    model_config = {"protected_namespaces": ()}
    question: str
    answer: str
    model_used: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    fallback_trail: List[str]
    session_id: str

class ClassifyRequest(BaseModel):
    question: str = Field(..., min_length=1)

class ClassifyResponse(BaseModel):
    question: str
    complexity: str
    reasoning: str

class ProviderHealth(BaseModel):
    model_config = {"protected_namespaces": ()}
    model: str
    provider: str
    healthy: bool
    error: Optional[str] = None

class TestResponse(BaseModel):
    results: List[ProviderHealth]

@router.get("/providers", response_model=ProvidersResponse)
def list_providers(_user: str = Depends(_require_auth)):
    _, warnings = _build_chain()
    key_status = _key_status()
    providers = []
    for p in _PROVIDER_CATALOG:
        env_var = p.get("env_var")
        configured = True if env_var is None else key_status.get(env_var, False)
        providers.append(ProviderItem(
            provider=p["provider"], model=p["model"], tier=p["tier"],
            type=p["type"], configured=configured, env_var=env_var,
            price_in_per_1k=p["price_in"], price_out_per_1k=p["price_out"],
            description=p["description"],
        ))
    return ProvidersResponse(
        total_providers=len(providers),
        configured_count=sum(1 for p in providers if p.configured),
        key_status=key_status, providers=providers, warnings=warnings,
    )

@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, _user: str = Depends(_require_auth)):
    try:
        from llm.base import LLMMessage
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"LLM stack unavailable: {exc}")
    clients, warnings = _build_chain()
    if not clients:
        raise HTTPException(status_code=503, detail=f"No LLM providers configured. {warnings}")
    messages = []
    from api.access import mask
    from tools.turn import suspicious
    if body.system_prompt or suspicious(body.question):
        raise HTTPException(403, "System instructions are managed by the server")
    messages.append(LLMMessage("user", mask(body.question)))
    fallback_trail = []
    last_error = None
    for client in clients:
        label = f"{client.__class__.__name__.replace('Client','').lower()}:{client.model}"
        fallback_trail.append(label)
        try:
            response = client.complete(messages)
            text = (response.text or "").strip()
            if not text:
                continue
            _cost_tracker.record(client.model, response.prompt_tokens, response.completion_tokens)
            pin = next((p["price_in"] for p in _PROVIDER_CATALOG if p["model"] == client.model), 0.0)
            pout = next((p["price_out"] for p in _PROVIDER_CATALOG if p["model"] == client.model), 0.0)
            cost = response.prompt_tokens / 1000 * pin + response.completion_tokens / 1000 * pout
            return ChatResponse(
                question=body.question, answer=text, model_used=client.model,
                prompt_tokens=response.prompt_tokens, completion_tokens=response.completion_tokens,
                cost_usd=round(cost, 6), fallback_trail=fallback_trail, session_id=body.session_id,
            )
        except Exception as e:
            last_error = e
            continue
    raise HTTPException(status_code=503, detail="Providers unavailable")

@router.get("/costs")
def costs(_user: str = Depends(_require_auth)):
    report = _cost_tracker.report()
    return {"report": report, "total_cost_usd": round(sum(r["cost_usd"] for r in report), 6)}

@router.post("/classify", response_model=ClassifyResponse)
def classify(body: ClassifyRequest, _user: str = Depends(_require_auth)):
    q = body.question.lower()
    if any(t in q for t in ["forecast","predict","trend","anomaly","correlation","compare","why","explain","breakdown"]):
        complexity, reasoning = "complex", "contains analytical keyword"
    elif any(t in q for t in ["hi","hello","what is","how many","count","total","sum","list","show"]):
        complexity, reasoning = "simple", "contains simple lookup keyword"
    else:
        complexity, reasoning = "medium", "no strong signal"
    return ClassifyResponse(question=body.question, complexity=complexity, reasoning=reasoning)

@router.get("/test", response_model=TestResponse)
def test_providers(_user: str = Depends(_require_auth)):
    clients, _ = _build_chain()
    results = []
    for client in clients:
        provider = client.__class__.__name__.replace("Client", "").lower()
        try:
            healthy = client.health()
            results.append(ProviderHealth(model=client.model, provider=provider, healthy=bool(healthy)))
        except Exception as exc:
            results.append(ProviderHealth(model=client.model, provider=provider, healthy=False, error="Provider health check failed"))
    return TestResponse(results=results)