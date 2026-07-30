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
        if not isinstance(parsed, (exp.Select, exp.Union, exp.With)):
            return SafetyResult(False, f"only SELECT allowed, got {type(parsed).__name__}")
        # scan for any forbidden keyword nodes
        upper = raw.upper()
        for kw in FORBIDDEN:
            if re.search(rf"\b{kw}\b", upper):
                return SafetyResult(False, f"forbidden keyword: {kw}")
        # enforce a LIMIT
        safe = self._ensure_limit(parsed)
        return SafetyResult(True, sanitized_sql=safe)

    def _ensure_limit(self, parsed: exp.Expression) -> str:
        try:
            if isinstance(parsed, exp.Select) and not parsed.args.get("limit"):
                parsed = parsed.limit(self.max_rows)
        except Exception:
            pass
        return parsed.sql(dialect=self.dialect)

    def timeout_prefix(self) -> str:
        """A statement-timeout hint for Postgres (applied by the connector)."""
        return f"SET statement_timeout = {self.timeout_seconds * 1000};"
