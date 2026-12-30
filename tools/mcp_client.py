"""Reference client for the local Lumina MCP server."""
import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def connect():
    env = {k: os.environ[k] for k in ("LUMINA_TOKEN", "LUMINA_PORT") if k in os.environ}
    params = StdioServerParameters(command=sys.executable, args=["-m", "tools.mcp_server"], env=env)
    async with stdio_client(params) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            yield session


async def main():
    if len(sys.argv) not in (1, 3):
        raise SystemExit("Use python -m tools.mcp_client [TOOL JSON_ARGUMENTS]")
    async with connect() as client:
        tools = (await client.list_tools()).tools
        if len(sys.argv) == 1:
            print(json.dumps([t.model_dump(exclude_none=True) for t in tools], indent=2))
            return
        name = sys.argv[1]
        if name not in {tool.name for tool in tools}:
            print("Tool not available", file=sys.stderr)
            return 1
        result = await client.call_tool(name, json.loads(sys.argv[2]))
        print(result.content[0].text)
        if result.isError:
            return 1


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception:
        sys.exit("MCP request failed. Check API, LUMINA_TOKEN and JSON arguments.")
