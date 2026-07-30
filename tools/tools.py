"""Agent tools (Phase 5.1): sql, rag, calculator, web_search, file.

Each tool exposes a uniform ``name``, ``description``, and ``run(**kwargs)`` so
it can be registered with agents and the MCP server. Heavy/network deps are
injected so tools are testable offline.
"""
from __future__ import annotations

import ast
import operator as op
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


class Tool:
    name: str = "tool"
    description: str = ""

    def run(self, **kwargs) -> Any:  # pragma: no cover - interface
        raise NotImplementedError

    def schema(self) -> Dict[str, Any]:
        return {"name": self.name, "description": self.description}


class SQLTool(Tool):
    name = "sql_tool"
    description = "Run a safe read-only SQL query and return rows."

    def __init__(self, connector: Any, safety: Any) -> None:
        self.connector, self.safety = connector, safety

    def run(self, sql: str, **_) -> Dict[str, Any]:
        res = self.safety.validate(sql)
        if not res.ok:
            return {"error": res.reason, "rows": []}
        rows = self.connector.execute(res.sanitized_sql)
        return {"rows": rows, "sql": res.sanitized_sql}


class RAGTool(Tool):
    name = "rag_tool"
    description = "Answer a question from indexed documents with citations."

    def __init__(self, pipeline: Any) -> None:
        self.pipeline = pipeline

    def run(self, question: str, **_) -> Dict[str, Any]:
        r = self.pipeline.run(question)
        return {"answer": r.answer, "citations": r.citations, "grounded": r.grounded}


class CalculatorTool(Tool):
    name = "calculator_tool"
    description = "Evaluate a safe arithmetic expression."

    _OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul,
            ast.Div: op.truediv, ast.Pow: op.pow, ast.Mod: op.mod,
            ast.USub: op.neg, ast.FloorDiv: op.floordiv}

    def _eval(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.BinOp):
            return self._OPS[type(node.op)](self._eval(node.left), self._eval(node.right))
        if isinstance(node, ast.UnaryOp):
            return self._OPS[type(node.op)](self._eval(node.operand))
        raise ValueError("unsupported expression")

    def run(self, expression: str, **_) -> Dict[str, Any]:
        try:
            return {"result": self._eval(ast.parse(expression, mode="eval").body)}
        except Exception as e:
            return {"error": str(e)}


class WebSearchTool(Tool):
    name = "web_search_tool"
    description = "Search the web (injectable backend)."

    def __init__(self, backend: Optional[Callable[[str], List[dict]]] = None) -> None:
        self.backend = backend

    def run(self, query: str, **_) -> Dict[str, Any]:
        if not self.backend:
            return {"results": [], "note": "no web backend configured"}
        return {"results": self.backend(query)}


class FileTool(Tool):
    name = "file_tool"
    description = "Read a text file from an allowed directory."

    def __init__(self, root: str = ".") -> None:
        self.root = Path(root).resolve()

    def run(self, path: str, **_) -> Dict[str, Any]:
        target = (self.root / path).resolve()
        if not str(target).startswith(str(self.root)):
            return {"error": "path escapes allowed root"}
        if not target.exists():
            return {"error": "not found"}
        return {"content": target.read_text(encoding="utf-8", errors="ignore")[:10000]}


def default_toolset(**tools: Tool) -> Dict[str, Tool]:
    return {t.name: t for t in tools.values()}
