"""Groq LLM client (llama3-70b, mixtral-8x7b).

The ``groq`` SDK is imported lazily so this module imports fine without it
installed or without network. SDK errors are mapped onto llm.errors.* so the
manager's fallback logic is provider-agnostic.
"""
from __future__ import annotations

from typing import Any, Iterator, List

from llm.base import LLMClientBase, LLMMessage, LLMResponse
from llm.errors import (
    EmptyResponseError,
    LLMTimeoutError,
    NetworkError,
    QuotaError,
    RateLimitError,
)

DEFAULT_MODEL = "llama-3.3-70b-versatile"



class GroqClient(LLMClientBase):
    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None,
                 timeout: float = 30.0, **kwargs: Any) -> None:
        super().__init__(model, **kwargs)
        self.api_key = api_key
        self.timeout = timeout
        self._client = None

    def _sdk(self):
        if self._client is None:
            try:
                from groq import Groq  # lazy
            except ImportError as e:  # pragma: no cover
                raise NetworkError(f"groq SDK not installed: {e}") from e
            self._client = Groq(api_key=self.api_key, timeout=self.timeout)
        return self._client

    @staticmethod
    def _map_error(exc: Exception) -> Exception:
        name = exc.__class__.__name__.lower()
        text = str(exc).lower()
        if "ratelimit" in name or "429" in text:
            return RateLimitError(str(exc))
        if "quota" in text or "insufficient" in text:
            return QuotaError(str(exc))
        if "timeout" in name or "timeout" in text:
            return LLMTimeoutError(str(exc))
        return NetworkError(str(exc))

    def complete(self, messages: List[LLMMessage], **kwargs: Any) -> LLMResponse:
        payload = [{"role": m.role, "content": m.content} for m in messages]
        try:
            resp = self._sdk().chat.completions.create(
                model=self.model, messages=payload, timeout=self.timeout, **kwargs
            )
        except Exception as e:  # noqa: BLE001
            raise self._map_error(e)
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise EmptyResponseError("Groq returned empty content")
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            text=text, model=self.model,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )

    def stream(self, messages: List[LLMMessage], **kwargs: Any) -> Iterator[str]:
        payload = [{"role": m.role, "content": m.content} for m in messages]
        try:
            stream = self._sdk().chat.completions.create(
                model=self.model, messages=payload, stream=True, **kwargs
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta
        except Exception as e:  # noqa: BLE001
            raise self._map_error(e)

    def health(self) -> bool:
        try:
            self.complete([LLMMessage("user", "ping")])
            return True
        except Exception:
            return False
