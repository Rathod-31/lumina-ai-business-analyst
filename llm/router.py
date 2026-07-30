"""
LLM Routes — /api/llm/*

  GET  /api/llm/providers   → List configured LLM providers + key status
  POST /api/llm/chat        → Generate response via full fallback chain
  GET  /api/llm/costs       → Cost tracker report (tokens + USD per model)
  POST /api/llm/classify    → Classify question complexity (simple/medium/complex)
  GET  /api/llm/test        → Health check all providers in chain

Fallback chain: Groq 70b → Groq 8b → Gemini Pro → Gemini Flash → Ollama llama3:8b
Cost tracker:  Module-level singleton — persists across requests.

Auth: Bearer token (Header-based, same pattern as all previous routes)
Config: reads from config.settings (which loads .env via Pydantic BaseSettings)
──────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import os
from collections import defaultdict
from typing import Any, Dict, List, Optional

from enum import Enum
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.security import decode_token


class Complexity(str, Enum):
    SIMPLE = "simple"
    MEDIUM = "medium"
    COMPLEX = "complex"


class ComplexityRouter:
    """Classify question complexity to determine initial LLM tier."""

    def classify(self, question: str) -> Complexity:
        q = question.lower()
        if any(w in q for w in ["forecast", "why", "explain", "reason", "cause", "scenario", "predict", "trend"]):
            return Complexity.COMPLEX
        if any(w in q for w in ["average", "compare", "breakdown", "group by", "summary", "category"]):
            return Complexity.MEDIUM
        return Complexity.SIMPLE

    def route(self, question: str) -> tuple[str, Complexity]:
        complexity = self.classify(question)
        model = "llama-3.3-70b-versatile" if complexity == Complexity.COMPLEX else "llama-3.1-8b-instant"
        return model, complexity


# ── Settings singleton (reads .env properly via Pydantic BaseSettings) ────────
try:
    from config.settings import settings as _settings
except ImportError:
    _settings = None  # type: ignore[assignment]


def _get_key(name: str) -> str:
    """
    Read an API key — first from the settings singleton (which loads .env),
    then fall back to raw os.environ as a safety net.
    This fixes the bug where os.environ.get() returned None even though
    .env had the key, because only Pydantic BaseSettings called load_dotenv.
    """
    if _settings is not None:
        val = getattr(_settings, name, "") or ""
        if val:
            return val
    return os.environ.get(name, "") or ""


# ── Auth helper ────────────────────────────────────────────────────────────────
def _require_auth(authorization: str = Header(...)) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.split(" ", 1)[1]
    payload = decode_token(token)
    if payload is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return payload.get("sub", "unknown")


# ── Provider catalog (static metadata) ────────────────────────────────────────
_PROVIDER_CATALOG: List[Dict[str, Any]] = [
    {
        "provider":    "groq",
        "model":       "llama-3.3-70b-versatile",
        "tier":        1,
        "type":        "cloud",
        "env_var":     "GROQ_API_KEY",
        "price_in":    0.00059,
        "price_out":   0.00079,
        "description": "Groq LPU – Llama 3.3 70B (strongest, fastest cloud)",
    },
    {
        "provider":    "groq",
        "model":       "llama-3.1-8b-instant",
        "tier":        2,
        "type":        "cloud",
        "env_var":     "GROQ_API_KEY",
        "price_in":    0.00005,
        "price_out":   0.00008,
        "description": "Groq LPU – Llama 3.1 8B (fast, cheap)",
    },
    {
        "provider":    "google",
        "model":       "gemini-1.5-pro",
        "tier":        3,
        "type":        "cloud",
        "env_var":     "GEMINI_API_KEY",
        "price_in":    0.00125,
        "price_out":   0.005,
        "description": "Google Gemini 1.5 Pro (large context)",
    },
    {
        "provider":    "google",
        "model":       "gemini-1.5-flash",
        "tier":        4,
        "type":        "cloud",
        "env_var":     "GEMINI_API_KEY",
        "price_in":    0.000075,
        "price_out":   0.0003,
        "description": "Google Gemini 1.5 Flash (fast, cheap)",
    },
    {
        "provider":    "ollama",
        "model":       "llama3:8b",
        "tier":        5,
        "type":        "local",
        "env_var":     None,
        "price_in":    0.0,
        "price_out":   0.0,
        "description": "Ollama local – Llama 3 8B (free, requires Ollama running)",
    },
]


# ── Cost tracker ───────────────────────────────────────────────────────────────
class _CostTracker:
    def __init__(self) -> None:
        self._tokens: Dict[str, Dict[str, int]] = defaultdict(lambda: {"in": 0, "out": 0})
        self._calls:  Dict[str, int]            = defaultdict(int)

    def record(self, model: str, prompt_tokens: int, completion_tokens: int) -> None:
        self._tokens[model]["in"]  += prompt_tokens
        self._tokens[model]["out"] += completion_tokens
        self._calls[model]         += 1

    def report(self) -> List[Dict[str, Any]]:
        rows = []
        catalog_price: Dict[str, tuple[float, float]] = {
            p["model"]: (p["price_in"], p["price_out"]) for p in _PROVIDER_CATALOG
        }
        for model, tok in self._tokens.items():
            pin, pout = catalog_price.get(model, (0.0, 0.0))
            cost = tok["in"] / 1000 * pin + tok["out"] / 1000 * pout
            rows.append({
                "model":             model,
                "calls":             self._calls[model],
                "prompt_tokens":     tok["in"],
                "completion_tokens": tok["out"],
                "cost_usd":          round(cost, 6),
            })
        return sorted(rows, key=lambda r: r["cost_usd"], reverse=True)


_cost_tracker = _CostTracker()


# ── Chain builder — THE FIX IS HERE ───────────────────────────────────────────
def _build_chain() -> tuple[List[Any], List[str]]:
    """
    Build the LLM client fallback chain.
    Reads API keys via _get_key() which uses the Pydantic settings singleton
    (that correctly loads .env) instead of raw os.environ (which is empty).
    """
    warnings_out: List[str] = []
    clients:      List[Any] = []

    groq_key   = _get_key("GROQ_API_KEY")
    gemini_key = _get_key("GEMINI_API_KEY")

    # ── Groq ──────────────────────────────────────────────────────────────────
    try:
        from llm.groq_client import GroqClient
        if groq_key:
            clients.append(GroqClient(model="llama-3.3-70b-versatile", api_key=groq_key))
            clients.append(GroqClient(model="llama-3.1-8b-instant",    api_key=groq_key))
        else:
            warnings_out.append("GROQ_API_KEY not set – Groq models skipped")
    except ImportError as e:
        warnings_out.append(f"GroqClient unavailable: {e}")

    # ── Gemini ────────────────────────────────────────────────────────────────
    try:
        from llm.gemini_client import GeminiClient
        if gemini_key:
            clients.append(GeminiClient(model="gemini-1.5-pro",   api_key=gemini_key))
            clients.append(GeminiClient(model="gemini-1.5-flash",  api_key=gemini_key))
        else:
            warnings_out.append("GEMINI_API_KEY not set – Gemini models skipped")
    except ImportError as e:
        warnings_out.append(f"GeminiClient unavailable: {e}")

    # ── Ollama (always last resort) ────────────────────────────────────────────
    try:
        from llm.ollama_client import OllamaClient
        clients.append(OllamaClient(model="llama3:8b"))
    except ImportError as e:
        warnings_out.append(f"OllamaClient unavailable: {e}")

    return clients, warnings_out


def _key_status() -> Dict[str, bool]:
    return {
        "GROQ_API_KEY":   bool(_get_key("GROQ_API_KEY")),
        "GEMINI_API_KEY": bool(_get_key("GEMINI_API_KEY")),
        "OLLAMA":         True,
    }


# ── Router ────────────────────────────────────────────────────────────────────
router = APIRouter(prefix="/api/llm", tags=["LLM"])


# ── Pydantic models ───────────────────────────────────────────────────────────
class ProviderItem(BaseModel):
    model_config = {"protected_namespaces": ()}
    provider:         str
    model:            str
    tier:             int
    type:             str
    configured:       bool
    env_var:          Optional[str]
    price_in_per_1k:  float
    price_out_per_1k: float
    description:      str


class ProvidersResponse(BaseModel):
    total_providers:  int
    configured_count: int
    key_status:       Dict[str, bool]
    providers:        List[ProviderItem]
    warnings:         List[str]


class ChatRequest(BaseModel):
    model_config = {"protected_namespaces": ()}
    question:      str          = Field(..., min_length=1, max_length=8000)
    session_id:    str          = Field(default="default")
    system_prompt: Optional[str] = None
    model_hint:    Optional[str] = None


class ChatResponse(BaseModel):
    model_config = {"protected_namespaces": ()}
    question:           str
    answer:             str
    model_used:         str
    prompt_tokens:      int
    completion_tokens:  int
    cost_usd:           float
    fallback_trail:     List[str]
    session_id:         str


class ClassifyRequest(BaseModel):
    question: str = Field(..., min_length=1)


class ClassifyResponse(BaseModel):
    question:   str
    complexity: str
    reasoning:  str


class ProviderHealth(BaseModel):
    model_config = {"protected_namespaces": ()}
    model:    str
    provider: str
    healthy:  bool
    error:    Optional[str] = None


class TestResponse(BaseModel):
    results: List[ProviderHealth]


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "/providers",
    response_model=ProvidersResponse,
    summary="List LLM Providers",
    description=(
        "List all configured LLM providers in the fallback chain with "
        "API key status, pricing, and tier order.\n\n"
        "**Fallback chain:** Groq 70b (tier 1) → Groq 8b (tier 2) → "
        "Gemini Pro (tier 3) → Gemini Flash (tier 4) → Ollama (tier 5).\n\n"
        "Set env vars in your .env file to enable cloud providers:\n"
        "- `GROQ_API_KEY=gsk_...`\n"
        "- `GEMINI_API_KEY=AIza...`"
    ),
)
def list_providers(
    _user: str = Depends(_require_auth),
) -> ProvidersResponse:
    _, warnings = _build_chain()
    key_status  = _key_status()

    providers: List[ProviderItem] = []
    for p in _PROVIDER_CATALOG:
        env_var = p.get("env_var")
        if env_var is None:
            configured = True   # Ollama — always available locally
        else:
            configured = key_status.get(env_var, False)

        providers.append(ProviderItem(
            provider=p["provider"],
            model=p["model"],
            tier=p["tier"],
            type=p["type"],
            configured=configured,
            env_var=env_var,
            price_in_per_1k=p["price_in"],
            price_out_per_1k=p["price_out"],
            description=p["description"],
        ))

    configured_count = sum(1 for p in providers if p.configured)

    return ProvidersResponse(
        total_providers=len(providers),
        configured_count=configured_count,
        key_status=key_status,
        providers=providers,
        warnings=warnings,
    )


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="LLM Chat (Fallback Chain)",
    description=(
        "Send a question through the full LLM fallback chain.\n\n"
        "**Routing:** ComplexityRouter classifies the question and selects "
        "the starting model tier. Simple → start cheap; Complex → start strong.\n\n"
        "**Fallback:** If the chosen model fails (rate limit, timeout, bad response), "
        "automatically tries the next tier.\n\n"
        "Requires at least one of GROQ_API_KEY, GEMINI_API_KEY, or Ollama running."
    ),
)
def chat(
    body: ChatRequest,
    _user: str = Depends(_require_auth),
) -> ChatResponse:
    try:
        from llm.manager   import LLMManager
        from llm.router    import ComplexityRouter
        from llm.validator import ResponseValidator
        from llm.errors    import LLMError
        from llm.base      import LLMMessage
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"LLM stack unavailable: {exc}")

    clients, warnings = _build_chain()
    if not clients:
        raise HTTPException(
            status_code=503,
            detail=(
                "No LLM providers configured. "
                "Set GROQ_API_KEY or GEMINI_API_KEY in .env, or start Ollama. "
                f"Warnings: {warnings}"
            ),
        )

    # ── Classify complexity ────────────────────────────────────────────────────
    complexity_router = ComplexityRouter()
    complexity        = complexity_router.classify(body.question).value

    # ── Build messages ─────────────────────────────────────────────────────────
    messages: List[Any] = []
    if body.system_prompt:
        messages.append(LLMMessage("system", body.system_prompt))
    messages.append(LLMMessage("user", body.question))

    # ── Generate with fallback ─────────────────────────────────────────────────
    manager       = LLMManager(clients)
    validator     = ResponseValidator()
    fallback_trail: List[str] = []
    last_error: Optional[Exception] = None

    # Tier offset: complex questions start at tier-1 (strongest), simple at tier-2
    start_index = 0 if complexity == "complex" else 1

    for client in clients[start_index:]:
        model_label = f"{client.__class__.__name__.replace('Client','').lower()}:{client.model}"
        fallback_trail.append(model_label)
        try:
            response = client.complete(messages)
            if not validator.is_valid(response.text):
                continue
            _cost_tracker.record(client.model, response.prompt_tokens, response.completion_tokens)
            pin  = next((p["price_in"]  for p in _PROVIDER_CATALOG if p["model"] == client.model), 0.0)
            pout = next((p["price_out"] for p in _PROVIDER_CATALOG if p["model"] == client.model), 0.0)
            cost = response.prompt_tokens / 1000 * pin + response.completion_tokens / 1000 * pout
            return ChatResponse(
                question=body.question,
                answer=response.text,
                model_used=client.model,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                cost_usd=round(cost, 6),
                fallback_trail=fallback_trail,
                session_id=body.session_id,
            )
        except LLMError as e:
            last_error = e
            continue
        except Exception as e:
            last_error = e
            continue

    raise HTTPException(
        status_code=503,
        detail=f"All LLM providers failed. Trail: {fallback_trail}. Last error: {last_error}",
    )


@router.get(
    "/costs",
    summary="Cost Tracker Report",
    description="Returns token usage and estimated USD cost per model since server start.",
)
def costs(_user: str = Depends(_require_auth)) -> Dict[str, Any]:
    report = _cost_tracker.report()
    total  = sum(r["cost_usd"] for r in report)
    return {
        "report":        report,
        "total_cost_usd": round(total, 6),
        "note":          "Costs reset on server restart. Ollama is always $0.00.",
    }


@router.post(
    "/classify",
    response_model=ClassifyResponse,
    summary="Classify Question Complexity",
    description="Classify a question as simple / medium / complex to determine starting LLM tier.",
)
def classify(
    body: ClassifyRequest,
    _user: str = Depends(_require_auth),
) -> ClassifyResponse:
    try:
        from llm.router import ComplexityRouter
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"Router unavailable: {exc}")

    router_   = ComplexityRouter()
    result    = router_.classify(body.question)
    return ClassifyResponse(
        question=body.question,
        complexity=result.value,
        reasoning=getattr(result, "reasoning", "keyword-based classification"),
    )


@router.get(
    "/test",
    response_model=TestResponse,
    summary="Health Check All Providers",
    description=(
        "Ping every configured provider to verify connectivity. "
        "Ollama requires local server running. Cloud providers require valid API keys."
    ),
)
def test_providers(_user: str = Depends(_require_auth)) -> TestResponse:
    clients, _ = _build_chain()
    results: List[ProviderHealth] = []

    for client in clients:
        provider = client.__class__.__name__.replace("Client", "").lower()
        try:
            healthy = client.health()
            results.append(ProviderHealth(
                model=client.model,
                provider=provider,
                healthy=bool(healthy),
            ))
        except Exception as exc:
            results.append(ProviderHealth(
                model=client.model,
                provider=provider,
                healthy=False,
                error=str(exc)[:200],
            ))

    return TestResponse(results=results)



