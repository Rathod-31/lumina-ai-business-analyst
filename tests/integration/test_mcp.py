"""Use disposable data, signed test identities and an actual stdio subprocess."""
import asyncio
import socket
import threading
import time

import pytest
import uvicorn

from api.security import create_access_token
from tests.integration.test_document_scope import client, pdf, upload
from tests.integration.test_sales_accuracy import facts
from tests.integration.test_dynamic_review import sums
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
    assert set(history.json()["entries"][-1]) == {"tool_name", "timestamp", "success", "retries", "duration_ms", "outcome"}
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
            batch = await session.call_tool("sales_summary", {
                "question": "Show sales in West and count orders in East and show units in North"})
            assert not batch.isError
            assert [list(t["results"][0]) for t in batch.structuredContent["task_results"]] == [
                ["total_revenue"], ["order_count"], ["total_units"]]
            assert (await session.call_tool("sales_summary", {
                "question": "Show revenue in West and count orders there"})).isError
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


@pytest.mark.parametrize("question", [
    "Show revenue in Central and orders in North",
    "Central ki sales aur North ke orders batao",
    "Show Central sales. How many orders in North?",
])
def test_multi_sales(client, facts, question):
    response = execute(client, "sales_summary", question=question)
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["verification"] == "evidence_checked" and not result["results"]
    a, b = result["task_results"]
    assert a["results"] == [{"total_revenue": float(sums(facts, "region")["Central"])}]
    assert b["results"] == [{"order_count": sum(row["region"] == "North" for row in facts)}]
    assert all(t["verification"] == "evidence_checked" and "sql" not in t for t in (a, b))
    assert [x["task"] for x in result["execution_trace"] if x["step"] == "verify"] == [1, 2]


@pytest.mark.parametrize("q", [
    "Show sales and orders in Central",
    "Show revenue in North and count orders in Mumbai",
    "Show revenue in West and count orders there",
    "Show revenue in East and count orders in South and show units in West and show sales in North",
    "Show revenue in West and find budget in West.pdf",
    "Find the highest revenue region and show its top 3 products",
    "Show revenue in West, show its top 3 products",
])
def test_unsupported_batch_does_not_run(client, monkeypatch, q):
    calls = []
    monkeypatch.setattr(client.app.state.orchestrator.sql_agent.connector, "execute", calls.append)
    assert execute(client, "sales_summary", question=q).status_code == 422
    assert not calls


def test_batch_partial_and_outage(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    fail_all = False

    def read(sql):
        if fail_all or "order_count" in sql:
            raise TimeoutError("private failure detail")
        return original(sql)

    monkeypatch.setattr(db, "execute", read)
    q = "Show sales in North and count orders in South"
    reply = execute(client, "sales_summary", question=q)
    assert reply.status_code == 200 and reply.json()["retries"] == 1
    result = reply.json()["result"]
    first, second = result["task_results"]
    assert result["verification"] == "partial"
    assert first["results"] and not second["results"] and "private failure detail" not in reply.text
    fail_all = True
    assert execute(client, "sales_summary", question=q).status_code == 503
    history = client.get("/api/mcp/history", headers=auth()).json()["entries"]
    assert not history[-1]["success"] and history[-1]["retries"] == 2
    assert q not in str(history) and "private failure detail" not in str(history)


def test_batch_policy(client, monkeypatch):
    calls = []
    monkeypatch.setattr(client.app.state.orchestrator.sql_agent.connector, "execute", calls.append)
    q = "Show sales in East and count orders in South"
    monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "alice")
    assert execute(client, "sales_summary", "bob", question=q).status_code == 403
    assert execute(client, "sales_summary", question=q + " by salary").status_code == 403
    assert not calls


def test_mcp_partial_verification(client, monkeypatch):
    engine = client.app.state.orchestrator
    original = engine.source

    def changed(state, tool):
        output = original(state, tool)
        if "orders" in state["question"]:
            output["results"][0]["order_count"] = 123456789
        return output

    monkeypatch.setattr(engine, "source", changed)
    r = execute(client, "sales_summary", question="Show revenue in North and count orders in West")
    result = r.json()["result"]
    assert result["verification"] == "partial" and "123456789" not in r.text
    a, b = result["task_results"]
    assert a["results"] and b["verification"] == "failed" and not b["results"]


def test_mcp_single_region_list(client, facts):
    r = execute(client, "sales_summary", question="Show revenue for East and South combined")
    totals = sums(facts, "region")
    result = r.json()["result"]
    assert "task_results" not in result
    assert result["results"] == [{"total_revenue": float(totals["East"] + totals["South"])}]


def last_event(client):
    return client.get("/api/mcp/history?limit=1", headers=auth()).json()["entries"][-1]


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("transient", [False, True])
def test_revoked_during_read(client, monkeypatch, batch, transient):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = []

    def revoke(sql):
        calls.append(sql)
        rows = original(sql)
        monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "")
        if transient:
            raise TimeoutError("private detail")
        return rows

    monkeypatch.setattr(db, "execute", revoke)
    q = "Show revenue in North" + (" and count orders in South" if batch else "")
    response = execute(client, "sales_summary", question=q)
    assert response.status_code == 403 and len(calls) == 1
    event = last_event(client)
    assert event["outcome"] == "denied" and not event["success"]
    assert "private detail" not in response.text and "result" not in response.json()


def test_partial_history_and_retry_isolation(client, monkeypatch):
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = []

    def fail_second(sql):
        calls.append(sql)
        if "order_count" in sql:
            raise TimeoutError("sensitive failure")
        return original(sql)

    monkeypatch.setattr(db, "execute", fail_second)
    q = "Show revenue in North and count orders in East and show units in South"
    r = execute(client, "sales_summary", question=q).json()
    assert len(calls) == 4 and calls[1] == calls[2]
    first, failed, last = r["result"]["task_results"]
    assert first["results"] and last["results"] and not failed["results"]
    event = last_event(client)
    assert event["outcome"] == "partial" and event["retries"] == 1
    assert event["tasks_checked"] == 2 and event["tasks_total"] == 3
    assert "sensitive failure" not in str(event) and "North" not in str(event)


@pytest.mark.parametrize("transient", [False, True])
def test_single_deadline_and_recovery(client, monkeypatch, transient):
    from database import read_budget
    clock = [0]
    monkeypatch.setattr(read_budget, "monotonic", lambda: clock[0])
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = []

    def late(sql):
        calls.append(sql)
        rows = original(sql)
        if len(calls) == 1:
            clock[0] += 16
            if transient:
                raise TimeoutError("private timeout")
        return rows

    monkeypatch.setattr(db, "execute", late)
    r = execute(client, "sales_summary", question="Show sales in North")
    assert r.status_code == 504 and len(calls) == 1
    assert "result" not in r.json() and "private" not in r.text
    event = last_event(client)
    assert event["outcome"] == "timeout" and not event["success"] and not event["retries"]
    assert execute(client, "sales_summary", question="Show sales in North").status_code == 200
    assert last_event(client)["outcome"] == "evidence_checked"


def test_batch_deadline_preserves_only_early_results(client, monkeypatch):
    from database import read_budget
    clock = [0]
    monkeypatch.setattr(read_budget, "monotonic", lambda: clock[0])
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    calls = []

    def slow(sql):
        calls.append(read_budget.remaining())
        rows = original(sql)
        clock[0] += 8
        return rows

    monkeypatch.setattr(db, "execute", slow)
    q = "Show revenue in East and count orders in West and show units in Central"
    response = execute(client, "sales_summary", question=q)
    assert calls == [15, 7]
    result = response.json()["result"]
    assert result["verification"] == "partial"
    a, b, c = result["task_results"]
    assert a["results"] and not b["results"] and not c["results"]
    assert b["verification"] == c["verification"] == "timeout"
    assert any(t["step"] == "deadline" and t["task"] == 3 for t in result["execution_trace"])
    event = last_event(client)
    assert event["tasks_checked"] == 1 and event["tasks_timed_out"] == 2


def test_sqlite_wait_restored(orchestrator):
    from database import read_budget
    db = orchestrator.sql_agent.connector
    before = db.execute("PRAGMA busy_timeout")
    with read_budget.limit(.2):
        assert db.execute("PRAGMA busy_timeout")[0]["timeout"] <= 200
    assert db.execute("PRAGMA busy_timeout") == before


def test_first_task_overruns_entire_batch(client, monkeypatch):
    from database import read_budget
    clock = [0]
    monkeypatch.setattr(read_budget, "monotonic", lambda: clock[0])
    calls = []

    def slow(sql):
        calls.append(sql)
        clock[0] = 17
        raise TimeoutError

    monkeypatch.setattr(client.app.state.orchestrator.sql_agent.connector, "execute", slow)
    r = execute(client, "sales_summary", question="Show sales in South and orders in North")
    assert len(calls) == 1 and r.status_code == 504
    event = last_event(client)
    assert event["outcome"] == "timeout" and event["tasks_timed_out"] == 2
    assert event["tasks_checked"] == 0 and event["retries"] == 0


def test_real_sqlite_interrupt_and_cleanup(orchestrator):
    from database import read_budget
    from sqlalchemy.exc import OperationalError
    db = orchestrator.sql_agent.connector
    before = db.execute("PRAGMA busy_timeout")
    with read_budget.limit(.05), pytest.raises((OperationalError, TimeoutError)) as failure:
        db.execute("WITH RECURSIVE seq(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM seq WHERE i<100000000) "
                   "SELECT sum(i) FROM seq")
    assert isinstance(failure.value, TimeoutError) or "interrupted" in str(failure.value)
    assert db.execute("PRAGMA busy_timeout") == before
    assert db.execute("SELECT 42 AS value") == [{"value": 42}]


def test_role_outage_isolated_and_recoverable(client, monkeypatch):
    import sqlite3
    from api import access

    def unavailable(user):
        raise sqlite3.OperationalError("private role detail")

    with monkeypatch.context() as patch:
        patch.setattr(access, "role", unavailable)
        sales = execute(client, "sales_summary", question="Show revenue in West")
        assert sales.status_code == 503 and "private" not in sales.text
        assert last_event(client)["outcome"] == "unavailable"
        assert execute(client, "calculator_tool", expression="2+3").status_code == 200
        docs = execute(client, "document_search", question="What is our budget?")
        assert docs.status_code == 200
        discovery = client.get("/api/mcp/tools", headers=auth())
        assert discovery.status_code == 503 and "private" not in discovery.text
    assert execute(client, "sales_summary", question="Show revenue in West").status_code == 200


def test_calculator_rechecks_access(client, monkeypatch):
    from api.routes import mcp_routes
    original = mcp_routes.calculate

    def revoke(expression):
        monkeypatch.setenv("LUMINA_MCP_TOOLS", "")
        return original(expression)

    monkeypatch.setattr(mcp_routes, "calculate", revoke)
    r = execute(client, "calculator_tool", expression="2+3")
    assert r.status_code == 403 and "result" not in r.json()
    assert last_event(client)["outcome"] == "denied"


def test_concurrent_sales_revocation_is_per_user(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    db = client.app.state.orchestrator.sql_agent.connector
    original = db.execute
    started, resume = threading.Event(), threading.Event()

    def pause_first(sql):
        rows = original(sql)
        if not started.is_set():
            started.set()
            assert resume.wait(10)
        return rows

    monkeypatch.setattr(db, "execute", pause_first)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(execute, client, "sales_summary", "paused_user", question="Show revenue in West")
        try:
            assert started.wait(10)
            monkeypatch.setenv("LUMINA_MCP_SALES_USERS", "active_user")
            other = execute(client, "sales_summary", "active_user", question="Count orders in East")
            assert other.status_code == 200 and other.json()["result"]["results"]
        finally:
            resume.set()
        denied = pending.result(timeout=10)
    assert denied.status_code == 403 and "result" not in denied.json()
    for user, outcome in [("paused_user", "denied"), ("active_user", "evidence_checked")]:
        history = client.get("/api/mcp/history?limit=1", headers=auth(user)).json()
        assert history["entries"][-1]["outcome"] == outcome
