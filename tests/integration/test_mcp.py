"""Use disposable data, signed test identities and an actual stdio subprocess."""
import asyncio
import socket
import threading
import time

import pytest
import uvicorn

from api.security import create_access_token
from tests.integration.test_document_scope import client, pdf, upload
from tools.mcp_client import connect


def auth(user="alice"):
    return {"Authorization": "Bearer " + create_access_token(user)}


def execute(client, name, user="alice", **args):
    return client.post("/api/mcp/execute", headers=auth(user),
                       json={"tool_name": name, "arguments": args})


@pytest.fixture(autouse=True)
def policy(monkeypatch):
    monkeypatch.delenv("LUMINA_MCP_TOOLS", raising=False)
    monkeypatch.delenv("LUMINA_MCP_SALES_USERS", raising=False)


def test_discovery_and_policy(client, monkeypatch):
    for path in ("tools", "history"):
        assert client.get("/api/mcp/" + path).status_code == 401
    assert client.post("/api/mcp/execute", json={"tool_name": "foo", "arguments": {}}).status_code == 401
    assert client.post("/api/mcp/register", headers=auth()).status_code == 403
    monkeypatch.setenv("LUMINA_MCP_TOOLS", "calculator_tool")
    tools = client.get("/api/mcp/tools", headers=auth()).json()["tools"]
    assert [t["name"] for t in tools] == ["calculator_tool"]
    assert tools[0]["parameters"]["required"] == ["expression"]
    for name in ("file_tool", "sql_tool", "document_search", "sales_summary"):
        assert execute(client, name).status_code == 403


@pytest.mark.parametrize("expression", ["2**30", "'abc'", "1/0", 42, "0x10"])
def test_bounded_math(client, expression):
    assert execute(client, "calculator_tool", expression=expression).status_code == 422


def test_history_is_private(client):
    execute(client, "calculator_tool", "audit_user", expression="999+25")
    history = client.get("/api/mcp/history", headers=auth("audit_user"))
    assert history.json()["entries"][-1]["success"]
    assert set(history.json()["entries"][-1]) == {"tool_name", "timestamp", "success", "retries", "duration_ms"}
    assert "999+25" not in history.text
    assert client.get("/api/mcp/history", headers=auth("observer")).json()["entries"] == []


def test_scoped_documents(client):
    upload(client, "West.pdf", pdf("West budget INR 4930."))
    query = dict(question="What is the West budget?")
    assert "4930" in execute(client, "document_search", **query).json()["result"]["analysis"]
    other = execute(client, "document_search", "bob", **query)
    assert other.json()["result"]["verification"] == "no_evidence" and "4930" not in other.text
    assert execute(client, "document_search", "bob", owner="alice", **query).status_code == 422


def test_sales_guards_and_recovery(client, monkeypatch):
    connector = client.app.state.orchestrator.sql_agent.connector
    original = connector.execute
    calls = []

    def read(sql):
        calls.append(sql)
        if len(calls) == 1:
            raise TimeoutError
        return original(sql)

    monkeypatch.setattr(connector, "execute", read)
    assert execute(client, "sales_summary", question="SELECT * FROM sales").status_code == 422
    assert execute(client, "sales_summary", question="revenue by salary").status_code == 403
    assert not calls
    result = execute(client, "sales_summary", question="Revenue by region").json()
    assert result["retries"] == 1 and len(calls) == 2
    assert result["result"]["verification"] == "evidence_checked"


def test_stdio_session(client, monkeypatch):
    async def run():
        async with connect() as session:
            tools = (await session.list_tools()).tools
            assert {t.name for t in tools} == {"calculator_tool", "sales_summary", "document_search"}
            bad = await session.call_tool("calculator_tool", {"expression": "1/0"})
            assert bad.isError
            good = await session.call_tool("calculator_tool", {"expression": "3*(4+5)"})
            assert good.structuredContent == {"result": 27}
            sales = await session.call_tool("sales_summary", {"question": "Revenue by region"})
            assert sales.structuredContent["results"]
            docs = await session.call_tool("document_search", {"question": "What is the West budget?"})
            assert "4930" in docs.structuredContent["analysis"]
            monkeypatch.setenv("LUMINA_MCP_TOOLS", "calculator_tool")
            assert len((await session.list_tools()).tools) == 1
            assert (await session.call_tool("sales_summary", {"question": "Revenue"})).isError

    upload(client, "West.pdf", pdf("West budget INR 4930."))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setenv("LUMINA_PORT", str(sock.getsockname()[1]))
        monkeypatch.setenv("LUMINA_TOKEN", create_access_token("alice"))
        server = uvicorn.Server(uvicorn.Config(client.app, lifespan="off", log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            asyncio.run(run())
        finally:
            server.should_exit = True
            thread.join(5)


def test_sales_permission_applies_to_discovery_and_calls(client, monkeypatch):
    monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "alice")
    for user, permitted in (("alice", True), ("bob", False)):
        tools = client.get("/api/mcp/tools", headers=auth(user)).json()["tools"]
        assert ("sales_summary" in {t["name"] for t in tools}) == permitted
        response = execute(client, "sales_summary", user, question="Revenue by region")
        assert response.status_code == (200 if permitted else 403)


def test_outage_is_bounded_and_redacted(client, monkeypatch):
    calls = []

    def unavailable(sql):
        calls.append(sql)
        raise TimeoutError("sensitive internal error")

    monkeypatch.setattr(client.app.state.orchestrator.sql_agent.connector, "execute", unavailable)
    response = execute(client, "sales_summary", question="Total revenue")
    assert response.status_code == 503 and len(calls) == 3
    history = client.get("/api/mcp/history", headers=auth())
    last = history.json()["entries"][-1]
    assert last["retries"] == 2 and not last["success"]
    assert "sensitive internal error" not in response.text + history.text
