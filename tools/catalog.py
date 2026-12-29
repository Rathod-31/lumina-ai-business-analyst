"""Shared schemas and access rules for local and stdio tools."""
import math
import os
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from tools.tools import CalculatorTool


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Calculation(Inputs):
    expression: str = Field(min_length=1, max_length=120, pattern=r"^[0-9. +*/%()-]+$")


class Question(Inputs):
    question: str = Field(min_length=1, max_length=500)


class Execute(Inputs):
    tool_name: str = Field(pattern=r"^[a-z_]{1,48}$")
    arguments: dict[str, Any]


class Catalog:
    specs = {
        "calculator_tool": ("Basic decimal arithmetic without powers.", Calculation, None),
        "sales_summary": ("Ask one sales question or up to three independent sales questions. Check task_results for separate answers.", Question, "sql_only"),
        "document_search": ("Find cited passages in your own uploaded documents.", Question, "rag_only"),
    }

    def enabled(self, user=None, *, only=None):
        names = os.getenv("LUMINA_MCP_TOOLS")
        allowed = set(self.specs)
        if only is not None:
            allowed.intersection_update({only})
        if names is not None:
            allowed.intersection_update(n.strip() for n in names.split(","))
        sales_users = os.getenv("LUMINA_MCP_SALES_USERS")
        if sales_users is not None and user is not None and user not in {
            u.strip() for u in sales_users.split(",") if u.strip()
        }:
            allowed.discard("sales_summary")
        if user is not None and "sales_summary" in allowed:
            from api.access import role
            if role(user) == "member":
                allowed.discard("sales_summary")
        return allowed

    def list_tools(self, user=None, *, only=None):
        enabled = self.enabled(user, only=only)
        return [dict(name=name, description=desc, parameters=model.model_json_schema())
                for name, (desc, model, _) in self.specs.items() if name in enabled]


_REGISTRY = Catalog()


def calculate(expression):
    if "**" in expression or not re.fullmatch(r"[0-9. +*/%()-]+", expression):
        raise ValueError
    value = CalculatorTool().run(expression=expression).get("result")
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError
    return {"result": value}
