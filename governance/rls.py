"""Row-Level Security: inject an ownership/scope filter into a validated SELECT.

Given a user's allowed scope (e.g. regions they may see), rewrites the query to
add a WHERE constraint using sqlglot so users can only read their rows.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

import sqlglot
from sqlglot import exp


@dataclass
class RowLevelSecurity:
    column: str = "region_id"          # the ownership column
    dialect: str = "postgres"

    def apply(self, sql: str, allowed_values: List) -> str:
        parsed = sqlglot.parse_one(sql, read=self.dialect)
        if not allowed_values:
            # deny-all: force an always-false predicate
            cond = exp.condition("1 = 0")
        else:
            vals = ", ".join(str(int(v)) if isinstance(v, (int, float)) else f"'{v}'"
                             for v in allowed_values)
            cond = exp.condition(f"{self.column} IN ({vals})")
        # sqlglot's .where() ANDs into any existing WHERE automatically.
        parsed = parsed.where(cond)
        return parsed.sql(dialect=self.dialect)
