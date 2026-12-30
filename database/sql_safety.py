"""SQL safety (Phase 4.6): sqlglot parse, SELECT-only, block writes/DDL,
injection heuristics, enforce row limit + statement timeout hints.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

FORBIDDEN = {"INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
             "CREATE", "GRANT", "REVOKE", "MERGE", "REPLACE", "CALL", "EXEC"}
_STACKED = re.compile(r";\s*\S")  # a second statement after ';'
_COMMENT_INJECT = re.compile(r"(--|#|/\*).*?(drop|delete|update|insert)", re.I | re.S)


@dataclass
class SafetyResult:
    ok: bool
    reason: str = ""
    sanitized_sql: str = ""


class SQLSafetyValidator:
    def __init__(self, dialect: str = "postgres", max_rows: int = 10000,
                 timeout_seconds: int = 30) -> None:
        self.dialect = dialect
        self.max_rows = max_rows
        self.timeout_seconds = timeout_seconds

    def validate(self, sql: str) -> SafetyResult:
        raw = sql.strip().rstrip(";").strip()
        if not raw:
            return SafetyResult(False, "empty SQL")
        # reject stacked queries + comment-based injection
        if _STACKED.search(sql.strip()):
            return SafetyResult(False, "multiple statements not allowed")
        if _COMMENT_INJECT.search(sql):
            return SafetyResult(False, "suspicious comment/injection pattern")
        # parse
        try:
            parsed = sqlglot.parse_one(raw, read=self.dialect)
        except Exception as e:
            return SafetyResult(False, f"unparseable SQL: {e}")
        if parsed is None:
            return SafetyResult(False, "no statement parsed")
        # must be a SELECT (or CTE ending in select)
        if not isinstance(parsed, (exp.Select, exp.Union)):
            return SafetyResult(False, f"only SELECT allowed, got {type(parsed).__name__}")
        # scan for any forbidden keyword nodes
        upper = raw.upper()
        for kw in FORBIDDEN:
            if re.search(rf"\b{kw}\b", upper):
                return SafetyResult(False, f"forbidden keyword: {kw}")
        # The outer result is bounded even for unions and explicit client limits.
        try:
            limit = parsed.args.get("limit")
            if limit is not None:
                value = limit.expression
                if not isinstance(value, exp.Literal) or not value.is_int or int(value.this) < 0:
                    return SafetyResult(False, "A nonnegative integer row limit is required")
            if limit is None or int(limit.expression.this) > self.max_rows:
                parsed = parsed.limit(self.max_rows)
            return SafetyResult(True, sanitized_sql=parsed.sql(dialect=self.dialect))
        except Exception:
            return SafetyResult(False, "Unable to enforce row limit")

    def timeout_prefix(self) -> str:
        """A statement-timeout hint for Postgres (applied by the connector)."""
        return f"SET statement_timeout = {self.timeout_seconds * 1000};"
