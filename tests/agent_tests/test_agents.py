"""Agent + fallback tests (Phase 9.5)."""
from llm.base import LLMClientBase, LLMResponse, LLMMessage
from llm.manager import LLMManager
from llm.errors import RateLimitError, LLMError


class _Fake(LLMClientBase):
    def __init__(self, model, behavior="ok"):
        super().__init__(model); self.behavior = behavior
    def complete(self, messages, **k):
        if self.behavior == "429":
            raise RateLimitError("429")
        return LLMResponse(text=f"ok {self.model}", model=self.model, completion_tokens=3)
    def stream(self, messages, **k):
        yield "ok"
    def health(self):
        return True


def test_llm_fallback_on_primary_failure():
    mgr = LLMManager(clients=[_Fake("primary", "429"), _Fake("secondary", "ok")])
    assert mgr.generate("q").model == "secondary"
    assert "primary:RateLimitError" in mgr.fallback_log


def test_all_fail_raises():
    mgr = LLMManager(clients=[_Fake("a", "429"), _Fake("b", "429")])
    try:
        mgr.generate("q")
        assert False
    except LLMError:
        assert True


def test_planner_routes(orchestrator):
    st = orchestrator.run("total revenue by region")
    assert st["route"] == "sql_only" and st["sql_valid"]
