"""Abstract base for LLM clients (Groq/Gemini/Ollama impls in Phase 2)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List


@dataclass
class LLMMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)


class LLMClientBase(ABC):
    """Uniform interface every LLM client implements (enables the fallback chain)."""

    def __init__(self, model: str, **kwargs: Any) -> None:
        self.model = model
        self.options = kwargs

    @abstractmethod
    def complete(self, messages: List[LLMMessage], **kwargs: Any) -> LLMResponse:
        """Return a full completion for the given messages."""

    @abstractmethod
    def stream(self, messages: List[LLMMessage], **kwargs: Any) -> Iterator[str]:
        """Yield completion tokens/chunks as they arrive."""

    @abstractmethod
    def health(self) -> bool:
        """Return True if the provider is reachable."""

    @property
    def name(self) -> str:
        return f"{self.__class__.__name__}({self.model})"
