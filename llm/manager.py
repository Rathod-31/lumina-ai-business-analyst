"""LLM manager: fallback chain + orchestration.

Fallback chain (default): Groq 70b -> Groq 8b -> Gemini Pro -> Gemini Flash -> Ollama llama3:8b.

On each request the manager:
  1. checks the semantic cache and returns on hit;
  2. iterates candidate clients, invoking each with a timeout;
  3. treats any FALLBACK_TRIGGER exception, or a response the validator
     rejects, as a signal to try the next client;
  4. records token spend and stores the result in the cache.

Clients are injected (list of LLMClientBase), so the manager is fully testable
with fakes and provider-agnostic. build_default_chain wires the real clients
from settings.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from langsmith import traceable
from llm.base import LLMClientBase, LLMMessage, LLMResponse
from llm.cache import SemanticCache
from llm.errors import FALLBACK_TRIGGERS, LLMError
from llm.token_budget import TokenBudgetManager, count_tokens
from llm.validator import ResponseValidator


@dataclass
class LLMManager:
    clients: List[LLMClientBase]
    validator: ResponseValidator = field(default_factory=ResponseValidator)
    budget: TokenBudgetManager = field(default_factory=TokenBudgetManager)
    cache: Optional[SemanticCache] = None
    fallback_log: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._by_model: Dict[str, LLMClientBase] = {c.model: c for c in self.clients}

    @traceable(name="LLM.generate", run_type="llm")
    def generate(
        self,
        question: str,
        *,
        messages: Optional[Sequence[LLMMessage]] = None,
        expect: str = "text",
        session_id: str = "default",
        min_length: int = 1,
    ) -> LLMResponse:
        self.fallback_log = []

        # 1) semantic cache
        if self.cache is not None:
            cached = self.cache.get(question)
            if cached is not None:
                self.fallback_log.append("cache_hit")
                return cached  # type: ignore[return-value]

        msgs = list(messages) if messages else [LLMMessage("user", question)]
        prompt_text = " ".join(m.content for m in msgs)
        last_error: Optional[Exception] = None

        # 2) iterate the chain in order
        for client in self.clients:
            est = count_tokens(prompt_text, client.model)
            if not self.budget.can_spend(session_id, client.model, est):
                self.fallback_log.append(f"{client.model}:budget_skip")
                continue
            try:
                resp = client.complete(list(msgs))
            except FALLBACK_TRIGGERS as e:
                last_error = e
                self.fallback_log.append(f"{client.model}:{e.__class__.__name__}")
                continue
            except Exception as e:
                last_error = e
                self.fallback_log.append(f"{client.model}:unexpected:{e.__class__.__name__}")
                continue

            # 3) validate
            vr = self.validator.validate(resp.text, expect=expect, min_length=min_length)
            if not vr.ok:
                last_error = LLMError(f"validation failed: {vr.reason}")
                self.fallback_log.append(f"{client.model}:invalid:{vr.reason}")
                continue

            # 4) record + cache
            spent = est + (resp.completion_tokens or count_tokens(resp.text, client.model))
            try:
                self.budget.record(session_id, client.model, spent)
            except Exception:
                pass
            if self.cache is not None:
                self.cache.set(question, resp)
            self.fallback_log.append(f"{client.model}:ok")
            return resp

        raise LLMError(
            f"All LLM clients failed. Trail: {self.fallback_log}. Last error: {last_error}"
        )


def build_default_chain() -> List[LLMClientBase]:
    """
    Wire the real 5-step fallback chain from settings.
    Reads GROQ_API_KEY and GEMINI_API_KEY via Pydantic settings (which loads .env).
    Returns empty list if no keys configured — caller must handle this.
    """
    try:
        from config.settings import settings
    except ImportError:
        return []

    import os

    # Read keys — settings object has already loaded .env
    groq_key   = getattr(settings, "GROQ_API_KEY",   None) or os.environ.get("GROQ_API_KEY",   "")
    gemini_key = getattr(settings, "GEMINI_API_KEY",  None) or os.environ.get("GEMINI_API_KEY", "")
    ollama_url = getattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model = getattr(settings, "OLLAMA_MODEL",  "llama3:8b")

    clients: List[LLMClientBase] = []

    # Groq
    if groq_key:
        try:
            from llm.groq_client import GroqClient
            clients.append(GroqClient(model="llama-3.3-70b-versatile", api_key=groq_key))
            clients.append(GroqClient(model="llama-3.1-8b-instant",    api_key=groq_key))
        except ImportError:
            pass

    # Gemini
    if gemini_key:
        try:
            from llm.gemini_client import GeminiClient
            clients.append(GeminiClient(model="gemini-1.5-pro",   api_key=gemini_key))
            clients.append(GeminiClient(model="gemini-1.5-flash",  api_key=gemini_key))
        except ImportError:
            pass

    # Ollama (always last resort)
    try:
        from llm.ollama_client import OllamaClient
        clients.append(OllamaClient(model=ollama_model))
    except ImportError:
        pass

    return clients