"""Local stdio MCP adapter. Authority stays with the authenticated Lumina API."""
import asyncio
import os

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool as MCPTool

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


def build_mcp_server(api: httpx.AsyncClient):
    server = Server("lumina")

    @server.list_tools()
    async def discover():
        try:
            response = await api.get("tools")
            tools = response.raise_for_status().json()["tools"]
            return [MCPTool(name=t["name"], description=t["description"],
                            inputSchema=t["parameters"]) for t in tools]
        except (httpx.HTTPError, KeyError, ValueError):
            raise RuntimeError("Discovery unavailable. Check API and login.") from None

    @server.call_tool(validate_input=False)
    async def execute(name: str, arguments: dict):
        # The API validates against the current allowlist and strict schemas on every call.
        try:
            response = await api.post("execute", json={"tool_name": name, "arguments": arguments})
            return response.raise_for_status().json()["result"]
        except httpx.HTTPStatusError as exc:
            raise ValueError({401: "Login required", 403: "Not permitted",
                              422: "Invalid tool arguments", 504: "Sales deadline reached"}.get(exc.response.status_code,
                                                                 "Tool unavailable")) from None
        except (httpx.HTTPError, ValueError, KeyError):
            raise RuntimeError("Tool unavailable") from None

    return server


async def main():
    token = os.environ.get("LUMINA_TOKEN")
    port = int(os.environ.get("LUMINA_PORT", "8000"))
    if not token or not 1 <= port <= 65535:
        raise SystemExit("Set LUMINA_TOKEN and a valid local LUMINA_PORT")
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}/api/mcp/",
                                 headers={"Authorization": f"Bearer {token}"},
                                 trust_env=False, timeout=20) as api:
        server = build_mcp_server(api)
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
