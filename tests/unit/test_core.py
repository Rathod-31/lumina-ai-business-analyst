"""Unit tests for core components (Phase 9.5)."""
from llm.validator import ResponseValidator
from llm.router import ComplexityRouter, Complexity
from llm.cache import SemanticCache
from database.sql_safety import SQLSafetyValidator
from database.semantic_layer import default_semantic_layer


def test_validator_blocks_unsafe_sql():
    v = ResponseValidator()
    assert v.validate("SELECT 1", expect="sql").ok
    assert not v.validate("DROP TABLE x", expect="sql").ok


def test_router_tiers():
    r = ComplexityRouter()
    assert r.classify("how many customers?") is Complexity.SIMPLE
    assert r.route("forecast why revenue dropped...")[0] == "llama-3.3-70b-versatile"


def test_semantic_cache_hit():
    emb = lambda t: [float(t.lower().count(w)) for w in ["a", "b", "c"]]
    c = SemanticCache(embed_fn=emb, threshold=0.9)
    c.set("a b c", {"x": 1})
    assert c.get("c b a") == {"x": 1}


def test_sql_safety_adds_limit_and_blocks():
    s = SQLSafetyValidator(dialect="sqlite", max_rows=50)
    r = s.validate("SELECT * FROM sales")
    assert r.ok and "LIMIT" in r.sanitized_sql.upper()
    assert not s.validate("DELETE FROM sales").ok
    assert not s.validate("SELECT 1; DROP TABLE sales").ok


def test_semantic_layer_resolves():
    sl = default_semantic_layer()
    sql = sl.build_sql("turnover", "by region")
    assert "SUM(revenue)" in sql and "region_id" in sql
