"""Google Gemini client (Flash and Flash-Lite). Lazy SDK import."""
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

DEFAULT_MODEL = "gemini-3.8-flash"


class GeminiClient(LLMClientBase):
    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None,
                 timeout: float = 30.0, **kwargs: Any) -> None:
        super().__init__(model, **kwargs)
        self.api_key = api_key
        self.timeout = timeout
        self._model = None

    def _sdk(self):
        if self._model is None:
            try:
                import google.generativeai as genai  # lazy
            except ImportError as e:  # pragma: no cover
                raise NetworkError(f"google-generativeai not installed: {e}") from e
            if self.api_key:
                genai.configure(api_key=self.api_key)
            self._model = genai.GenerativeModel(self.model)
        return self._model

    @staticmethod
    def _map_error(exc: Exception) -> Exception:
        name = exc.__class__.__name__.lower()
        text = str(exc).lower()
        if "resourceexhausted" in name or "429" in text or "rate" in text:
            return RateLimitError(str(exc))
        if "quota" in text or "billing" in text:
            return QuotaError(str(exc))
        if "deadline" in name or "timeout" in text:
            return LLMTimeoutError(str(exc))
        return NetworkError(str(exc))

    @staticmethod
    def _to_prompt(messages: List[LLMMessage]) -> str:
        # Gemini takes a single prompt; flatten roles.
        return "\n".join(f"{m.role.upper()}: {m.content}" for m in messages)

    def complete(self, messages: List[LLMMessage], **kwargs: Any) -> LLMResponse:
        try:
            resp = self._sdk().generate_content(
                self._to_prompt(messages),
                request_options={"timeout": self.timeout},
            )
        except Exception as e:  # noqa: BLE001
            raise self._map_error(e)
        text = (getattr(resp, "text", "") or "").strip()
        if not text:
            raise EmptyResponseError("Gemini returned empty content")
        usage = getattr(resp, "usage_metadata", None)
        prompt = getattr(usage, "prompt_token_count", 0) or 0
        total = getattr(usage, "total_token_count", 0) or 0
        return LLMResponse(text=text, model=self.model, prompt_tokens=prompt,
                           completion_tokens=max(0, total - prompt))

    def stream(self, messages: List[LLMMessage], **kwargs: Any) -> Iterator[str]:
        try:
            for chunk in self._sdk().generate_content(
                self._to_prompt(messages), stream=True
            ):
                if getattr(chunk, "text", None):
                    yield chunk.text
        except Exception as e:  # noqa: BLE001
            raise self._map_error(e)

    def health(self) -> bool:
        try:
            self.complete([LLMMessage("user", "ping")])
            return True
        except Exception:
            return False
