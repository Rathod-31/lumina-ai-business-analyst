"""LLM error taxonomy — these signal the manager to fall back to the next client.

Each concrete client maps its SDK's exceptions onto these so the manager can
react uniformly (Phase 2.6 fallback triggers).
"""
from __future__ import annotations


class LLMError(Exception):
    """Base class for all recoverable LLM errors (trigger fallback)."""


class RateLimitError(LLMError):
    """HTTP 429 / provider rate limit hit."""


class QuotaError(LLMError):
    """Quota / billing exhausted."""


class LLMTimeoutError(LLMError):
    """Call exceeded the allowed time budget (>30s default)."""


class EmptyResponseError(LLMError):
    """Provider returned an empty / whitespace-only response."""


class NetworkError(LLMError):
    """Connection failure / DNS / provider unreachable."""


# Exceptions that always mean "try the next client".
FALLBACK_TRIGGERS: tuple[type[BaseException], ...] = (
    RateLimitError,
    QuotaError,
    LLMTimeoutError,
    EmptyResponseError,
    NetworkError,
    TimeoutError,
    ConnectionError,
)
