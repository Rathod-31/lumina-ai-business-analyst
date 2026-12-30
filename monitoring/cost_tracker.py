"""LLM cost tracker.

Tracks token spend per model/session and converts to $ using a price table
(per 1K tokens). Unknown models fall back to a default rate so tracking never
breaks. Integrates with the Phase 2 token budget + Prometheus metrics.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Dict

# USD per 1K tokens (input, output) — approximate, edit as needed.
PRICE_TABLE: Dict[str, tuple] = {
    # Groq models (current)
    "llama-3.3-70b-versatile": (0.00059, 0.00079),
    "llama-3.1-8b-instant": (0.00005, 0.00008),
    "llama-3.1-70b-versatile": (0.00059, 0.00079),
    
    # Groq models (legacy - kept for backward compatibility)
    "llama3-70b-8192": (0.00059, 0.00079),
    "mixtral-8x7b-32768": (0.00024, 0.00024),
    
    # Gemini text pricing, USD per 1K tokens. Flash promotional rates end in 2026.
    "gemini-3.8-flash": (0.00075, 0.00375) if datetime.now(timezone.utc).year < 2027 else (0.0015, 0.0075),
    "gemini-3.5-flash-lite": (0.0003, 0.0025),
    # Gemini models
    "gemini-1.5-pro": (0.00125, 0.005),
    "gemini-1.5-flash": (0.000075, 0.0003),
    "gemini-2.0-flash": (0.000075, 0.0003),
    
    # Local Ollama (free)
    "llama3:8b": (0.0, 0.0),
    "llama3.1:8b": (0.0, 0.0),
}
DEFAULT_RATE = (0.001, 0.002)




@dataclass
class CostTracker:
    prices: Dict[str, tuple] = field(default_factory=lambda: dict(PRICE_TABLE))
    _by_model: Dict[str, float] = field(default_factory=lambda: defaultdict(float))
    _by_session: Dict[str, float] = field(default_factory=lambda: defaultdict(float))
    _tokens: Dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def rate(self, model: str) -> tuple:
        return self.prices.get(model, DEFAULT_RATE)

    def record(self, model: str, prompt_tokens: int, completion_tokens: int,
               session_id: str = "default") -> float:
        pin, pout = self.rate(model)
        cost = (prompt_tokens / 1000) * pin + (completion_tokens / 1000) * pout
        self._by_model[model] += cost
        self._by_session[session_id] += cost
        self._tokens[model] += prompt_tokens + completion_tokens
        return round(cost, 6)

    def total(self) -> float:
        return round(sum(self._by_model.values()), 6)

    def by_model(self) -> Dict[str, float]:
        return {k: round(v, 6) for k, v in self._by_model.items()}

    def by_session(self, session_id: str) -> float:
        return round(self._by_session[session_id], 6)

    def report(self) -> Dict[str, object]:
        return {"total_usd": self.total(), "by_model": self.by_model(),
                "tokens": dict(self._tokens)}
