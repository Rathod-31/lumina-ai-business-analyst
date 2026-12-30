from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from api.routes import llm_routes
from config.settings import settings
from llm.base import LLMResponse
from llm.errors import LLMError, LLMTimeoutError, QuotaError, RateLimitError
from llm.manager import LLMManager, build_default_chain
from scripts.check_providers import check


@pytest.fixture
def chain(monkeypatch):
    monkeypatch.setattr("llm.manager.count_tokens", lambda *_: 2)
    for key in ("GROQ", "GEMINI"):
        monkeypatch.setattr(settings, key + "_API_KEY", "")
        monkeypatch.setattr(settings, key + "_API_KEYS", " synthetic-test, backup")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "local:test")
    return build_default_chain()


def test_routes_use_same_configured_chain(chain):
    models = [c.model for c in chain]
    assert len(models) == 5 and models[-1] == "local:test"
    assert all(c.api_key == "synthetic-test" for c in chain[:-1])
    assert [c.model for c in llm_routes._build_chain()[0]] == models
    catalog = llm_routes.list_providers("test")
    assert catalog.configured_count == 5
    assert [p.model for p in catalog.providers] == models


@pytest.mark.parametrize("via_api", [True, False])
def test_last_resort(chain, monkeypatch, via_api):
    for client, error in zip(chain, [RateLimitError(), LLMTimeoutError(), QuotaError()]):
        monkeypatch.setattr(client, "complete", Mock(side_effect=error))
    chain[3].complete = Mock(return_value=LLMResponse("  ", chain[3].model))
    chain[4].complete = Mock(return_value=LLMResponse("answer", chain[4].model))
    if via_api:
        monkeypatch.setattr(llm_routes, "_build_chain", lambda: (chain, []))
        result = llm_routes.chat(llm_routes.ChatRequest(question="Test sales"), "test")
        assert result.answer == "answer" and len(result.fallback_trail) == 5
    else:
        assert LLMManager(chain).generate("Test sales").text == "answer"
    assert all(c.complete.call_count == 1 for c in chain)


def test_failure_does_not_return_provider_payload(chain, monkeypatch):
    for client in chain:
        client.complete = Mock(side_effect=RuntimeError("private-marker"))
    with pytest.raises(LLMError) as exc:
        LLMManager(chain).generate("test")
    assert "private-marker" not in str(exc.value)
    monkeypatch.setattr(llm_routes, "_build_chain", lambda: (chain, []))
    with pytest.raises(HTTPException) as response:
        llm_routes.chat(llm_routes.ChatRequest(question="test"), "test")
    assert response.value.status_code == 503 and "private-marker" not in response.value.detail


def test_probe_only_contacts_requested_provider(chain, monkeypatch):
    for client in chain:
        client.complete = Mock(return_value=LLMResponse("ok", client.model))
    monkeypatch.setattr("scripts.check_providers.build_default_chain", lambda: chain)
    assert check("groq") == 0
    assert [c.complete.call_count for c in chain] == [1, 1, 0, 0, 0]


@pytest.mark.parametrize("name, healthy", [("other", False), ("local:test", True)])
def test_ollama_health_requires_configured_model(chain, name, healthy):
    local = chain[-1]
    local._client = Mock()
    local._client.list.return_value = {"models": [{"model": name}]}
    assert local.health() is healthy
