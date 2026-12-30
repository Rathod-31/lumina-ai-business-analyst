"""Ollama local client (llama3:8b). Lazy SDK import; final fallback in the chain."""
from __future__ import annotations

from typing import Any, Iterator, List

from config.settings import settings
from llm.base import LLMClientBase, LLMMessage, LLMResponse
from llm.errors import EmptyResponseError, LLMTimeoutError, NetworkError

DEFAULT_MODEL = "llama3:8b"



class OllamaClient(LLMClientBase):
    def __init__(self, model: str | None = None, base_url: str | None = None,
                timeout: float = 180.0, **kwargs: Any) -> None:
        super().__init__(model or settings.OLLAMA_MODEL or DEFAULT_MODEL, **kwargs)
        self.base_url = base_url or settings.OLLAMA_BASE_URL
        self.timeout = timeout
        self._client = None

    def _sdk(self):
        if self._client is None:
            try:
                from ollama import Client  # lazy
            except ImportError as e:  # pragma: no cover
                raise NetworkError(f"ollama SDK not installed: {e}") from e
            self._client = Client(host=self.base_url, timeout=self.timeout)
        return self._client

    @staticmethod
    def _map_error(exc: Exception) -> Exception:
        text = str(exc).lower()
        if "timeout" in text:
            return LLMTimeoutError(str(exc))
        return NetworkError(str(exc))

    def complete(self, messages: List[LLMMessage], **kwargs: Any) -> LLMResponse:
        payload = [{"role": m.role, "content": m.content} for m in messages]
        try:
            resp = self._sdk().chat(model=self.model, messages=payload, **kwargs)
        except Exception as e:  # noqa: BLE001
            raise self._map_error(e)
        text = (resp.get("message", {}).get("content", "") or "").strip()
        if not text:
            raise EmptyResponseError("Ollama returned empty content")
        return LLMResponse(
            text=text, model=self.model,
            prompt_tokens=resp.get("prompt_eval_count", 0) or 0,
            completion_tokens=resp.get("eval_count", 0) or 0,
        )

    def stream(self, messages: List[LLMMessage], **kwargs: Any) -> Iterator[str]:
        payload = [{"role": m.role, "content": m.content} for m in messages]
        try:
            for chunk in self._sdk().chat(model=self.model, messages=payload, stream=True):
                piece = chunk.get("message", {}).get("content")
                if piece:
                    yield piece
        except Exception as e:  # noqa: BLE001
            raise self._map_error(e)

    def health(self) -> bool:
        try:
            models = self._sdk().list().get("models", [])
            return any(item.get("model", item.get("name")) in {self.model, self.model + ":latest"}
                       for item in models)
        except Exception:
            return False
