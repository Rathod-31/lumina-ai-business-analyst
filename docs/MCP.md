# Use Lumina tools from an MCP client

The local Model Context Protocol server speaks stdio. It forwards discovery and calls to the authenticated Lumina API on IPv4 loopback. The bundled Python client launches a fresh server process. Chat continues to use LangGraph directly. MCP clients can explicitly request a single verified read without changing chat history.

## Try it locally

Install the project dependencies and start the API from the repository root with the sample sales database configured.

```bash
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Sign in to your local API. In a second Bash terminal, enter your short-lived access token at the hidden prompt. Keep it out of repository files and command arguments.

```bash
read -rs -p 'Lumina access token ' LUMINA_TOKEN
export LUMINA_TOKEN
python -m tools.mcp_client
python -m tools.mcp_client calculator_tool '{"expression":"(1200-900)/900*100"}'
python -m tools.mcp_client sales_summary '{"question":"Revenue by region"}'
python -m tools.mcp_client document_search '{"question":"What is the West budget?"}'
unset LUMINA_TOKEN
```

For document search, upload a relevant file under the same account first. Use the Python client programmatically for private questions so they stay out of shell history. For another trusted desktop MCP host, launch the virtual environment's Python with arguments `-m tools.mcp_server` from this repository. Pass the token through its secret manager. Set `LUMINA_PORT` if the API uses another local port.

## Access and behavior

| Tool | Input | Scope |
| --- | --- | --- |
| calculator_tool | expression | Up to 120 characters of basic arithmetic without powers |
| sales_summary | question | Supported SQLite sales aggregates with validated SQL and at most two retries on transient read failures |
| document_search | question | Current account's documents with citation verification |

The API verifies the bearer token on every discovery and execution request. Questions matching the sensitive-term check are refused. Use the interactive analysis flow for confirmation. This keyword check cannot identify every sensitive request.

- Set `LUMINA_MCP_TOOLS` on the API to a comma-separated subset of these names. An empty value disables all three. Unset allows all three for authenticated users.
- Set `LUMINA_MCP_SALES_USERS` to a comma-separated list of exact usernames to narrow sales access. An empty value disables sales access. Unset permits all authenticated users to query the shared sales database. These controls apply only to MCP routes.
- The deployment controls tool registration. The former file reader, raw SQL tool and metadata registration are unavailable through MCP. Clients using the old execute response should read `result` and handle HTTP errors. Input arguments are no longer echoed.
- `GET /api/mcp/history` filters a rolling 500-entry process-local buffer by caller. It includes outcome, tool, retry count, timestamp and duration. This is temporary telemetry. It resets on restart and excludes requests rejected before dispatch.
- An invalid tool call returns an MCP error without ending the session. Check authentication and local API availability if discovery fails. The client timeout does not guarantee cancellation of database work.

## Verify

Run `python -m pytest tests/integration/test_mcp.py -q` against disposable data. Tests start a real stdio subprocess and a temporary loopback API. The sample database fixture resets the sample data. Remote MCP hosting and multi-worker telemetry are outside this setup.
