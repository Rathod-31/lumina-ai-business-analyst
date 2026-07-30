"""MCP server exposing all tools (Phase 5.2).

Registers the toolset over the Model Context Protocol so agents and external
MCP clients share one tool interface. The `mcp` SDK is imported lazily; a
registry API (`list_tools`/`call_tool`) works without it for testing and for
in-process use.
"""
from __future__ import annotations

from typing import Any, Dict, List

from tools.tools import Tool


class MCPToolRegistry:
    """Framework-agnostic tool registry (also the fallback when mcp SDK absent)."""

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def register_many(self, tools: Dict[str, Tool]) -> None:
        for t in tools.values():
            self.register(t)

    def list_tools(self) -> List[Dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Any:
        if name not in self._tools:
            raise KeyError(f"unknown tool: {name}")
        return self._tools[name].run(**arguments)


def build_mcp_server(registry: MCPToolRegistry):
    """Wrap the registry in a real MCP Server (lazy import)."""
    from mcp.server import Server  # lazy
    server = Server("ai-business-analyst")

    @server.list_tools()
    async def _list():  # pragma: no cover - needs mcp runtime
        from mcp.types import Tool as MCPTool
        return [MCPTool(name=s["name"], description=s["description"], inputSchema={"type": "object"})
                for s in registry.list_tools()]

    @server.call_tool()
    async def _call(name: str, arguments: dict):  # pragma: no cover
        return registry.call_tool(name, arguments)

    return server
