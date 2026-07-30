"""Response quality validator (Phase 2.7).

Checks an LLM response against the caller's expectation:
  - "text": non-empty, meets a minimum length
  - "sql" : looks like a safe single read-only SELECT/CTE (deep sqlglot parse
            happens later in Phase 4.6; this is a fast gate)
  - "json": parses as JSON

Returns a ValidationResult so the manager can reject and fall back.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

Expectation = Literal["text", "sql", "json"]

_FORBIDDEN_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|merge)\b",
    re.IGNORECASE,
)
_SQL_START = re.compile(r"^\s*(with|select)\b", re.IGNORECASE)


@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""


class ResponseValidator:
    def __init__(self, min_length: int = 1) -> None:
        self.min_length = min_length

    def validate(self, text: str, expect: Expectation = "text",
                 min_length: int | None = None) -> ValidationResult:
        min_len = self.min_length if min_length is None else min_length
        if text is None or not text.strip():
            return ValidationResult(False, "empty response")
        if len(text.strip()) < min_len:
            return ValidationResult(False, f"below min length {min_len}")

        if expect == "sql":
            return self._validate_sql(text)
        if expect == "json":
            return self._validate_json(text)
        return ValidationResult(True)

    def _validate_sql(self, text: str) -> ValidationResult:
        sql = text.strip().rstrip(";")
        # strip code fences if present
        sql = re.sub(r"^```(?:sql)?|```$", "", sql, flags=re.IGNORECASE).strip()
        if _FORBIDDEN_SQL.search(sql):
            return ValidationResult(False, "contains a forbidden write/DDL keyword")
        if not _SQL_START.match(sql):
            return ValidationResult(False, "does not start with SELECT/WITH")
        return ValidationResult(True)

    def _validate_json(self, text: str) -> ValidationResult:
        candidate = text.strip()
        candidate = re.sub(r"^```(?:json)?|```$", "", candidate, flags=re.IGNORECASE).strip()
        try:
            json.loads(candidate)
        except (json.JSONDecodeError, ValueError) as e:
            return ValidationResult(False, f"invalid JSON: {e}")
        return ValidationResult(True)
