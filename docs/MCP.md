# Use Lumina tools from an MCP client

The local Model Context Protocol server speaks stdio. It forwards discovery and calls to the authenticated Lumina API on IPv4 loopback. The bundled Python client launches a fresh server process. Authenticated chat uses LangGraph with in-memory MCP sessions and the same tool catalog. MCP clients can request verified reads without changing chat history.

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
| sales_summary | question | Validated SQLite aggregates, with up to two retries for a single read or one retry per task in a batch |
| document_search | question | Current account's documents with citation verification |

The API verifies the bearer token on every discovery and execution request. Questions matching the sensitive-term check are refused. Use the interactive analysis flow for confirmation. This keyword check cannot identify every sensitive request.

- Set `LUMINA_MCP_TOOLS` on the API to a comma-separated subset of these names. An empty value disables all three. Unset allows all three for authenticated users.
- Set `LUMINA_MCP_SALES_USERS` to a comma-separated list of exact usernames to narrow sales access. An empty value disables sales access. Unset permits analysts and administrators to query the shared sales database. Members cannot use the sales tool. See [Security](SECURITY.md) for environment defaults. These controls govern MCP calls from both authenticated chat and external clients. Separate non-MCP endpoints need independent access controls.
- The deployment controls tool registration. The former file reader, raw SQL tool and metadata registration are unavailable through MCP. Clients using the old execute response should read `result` and handle HTTP errors. Input arguments are no longer echoed.
- `GET /api/mcp/history` filters a rolling 500-entry process-local buffer by caller. It includes outcome, tool, retry count, timestamp and duration. This is temporary telemetry. It resets on restart and excludes requests rejected before dispatch.
- An invalid tool call returns an MCP error without ending the session. Check authentication and local API availability if discovery fails. The client timeout does not guarantee cancellation of database work.

## Tool selection in chat

For a signed-in analysis turn the supervisor builds a plan before reading evidence. Each planned call opens a single-use MCP session limited to that account, tool and argument set. The Python SDK exchanges requests in memory, without copying the bearer token into graph state. The chat audit trail records these calls separately from the HTTP tool history.

| Example | Selected tools |
| --- | --- |
| Calculate (1200-900)/900*100 | Calculator |
| Revenue by region | Sales summary |
| What is the budget in plan.txt? | Document search |
| Show revenue by region and find budget in plan.txt | Sales and document reads, optionally parallel |

The selection score is a heuristic. For positive intent scores it divides the winning score by the sum of the top two scores plus two. Arithmetic gets 1 for a matching expression. A fallback intent gets 0.45. A score below 0.5 requires clarification before a sales read. The score does not measure answer correctness.

The chat sales tool accepts supported natural-language SQLite queries. Raw SQL in the database interface requires administrator access. No direct read is attempted after a tool denial. A hybrid turn can return a partial answer from the remaining source. Altered transport data is rejected before merging. The verifier still checks sales metrics and citation ownership. Unverifiable citations suppress publication.

Common attempts to override instructions are filtered before planning. Pattern matching can miss paraphrases. Documents are evidence only and cannot add a tool call. Document responses skip the language-model recommendation step. The chat confirmation flow still applies to flagged questions. Standalone MCP reads reject flagged questions. Trusted offline runs without an account continue to use their injected agents.

## Permission changes during a call

External execution and chat check the selected tool again before accepting its output. If that check detects revoked access, the tool output is discarded. External callers receive HTTP 403. Chat records a denied tool step and can still use other authorized sources. Data already returned to a client cannot be recalled.

When the sales role lookup fails with a SQLite error, full discovery and affected external sales calls return HTTP 503. The calculator and document search skip the sales role lookup when invoked directly. They still require authentication and their own tool permissions. A client that requires full discovery may have to retry after the role store recovers.

## Usage and timing

The analysis response and final streaming event include `tool_plan`, `usage` and `execution_trace`. Expand the chat audit panel to inspect them. Each tool duration includes its inner steps. Parallel timings overlap.

The optional server setting `LUMINA_RATES_PER_MILLION` accepts a JSON object keyed by exact model ID. Each value is a two-number array of input and output USD rates per million tokens. For example, `{"fixture":[1,2]}` is a synthetic rate for testing. Unpriced calls and unavailable counts produce a null estimate. No model calls means zero model cost.

Usage covers agent completion calls and counts returned to the agent. It estimates the value of returned text, including cached responses when they carry counts. Provider fallback attempts, infrastructure, embeddings and reranking are outside this estimate. Use provider records for billing.

## Verify

Run `python -m pytest tests/integration/test_mcp.py tests/integration/test_chat_tools.py -q` against disposable data. Tests start a real stdio subprocess and a temporary loopback API. The sample database fixture resets the sample data. Remote MCP hosting and multi-worker telemetry are outside this setup.

## Independent sales questions through MCP

Use the existing sales tool for one question or two to three independent questions. Name the region and time period separately in each task.

```bash
python -m tools.mcp_client sales_summary '{"question":"Show revenue in West and count orders in East"}'
python -m tools.mcp_client sales_summary '{"question":"West ki sales aur East ke orders batao"}'
```

Single questions keep the existing response format. A batch returns an ordered `task_results` array with each task's normalized question, analysis, verified rows and verification status. The combined `analysis` summarizes all tasks. Top-level `results` remains empty for batches. Internal SQL is omitted. External calls run sequentially and recheck sales access for each task.

Inspect `verification` before consuming results. A partial response keeps verified tasks and withholds failed rows. The batch reads run separately and may see different database snapshots.

External MCP sales calls share a 15-second budget across tasks and retries. SQLite checks the deadline during execution and limits lock waits. This is cooperative and cannot force every operation to stop immediately. Late results are discarded. Tasks that miss the deadline or cannot start in time show `timeout`. Access is checked before each SQL attempt and again before returning the result. If access is revoked, the entire response is withheld, including earlier verified rows.

| HTTP status | Meaning |
| --- | --- |
| 200 | Inspect the result for complete or partial verification |
| 403 | Permission denied or question blocked |
| 422 | Invalid arguments or unsupported question |
| 503 | Reads failed without a verified result |
| 504 | Deadline reached without a verified result |

History records delivery in `success` and the verification or failure state in `outcome`. For batches with task statuses, `tasks_total`, `tasks_checked` and `tasks_timed_out` count all tasks, verified tasks and timed-out tasks respectively. Use chat for dependent regional workflows and mixed document requests. The MCP adapter reports HTTP failures as tool errors.

Run `python -m pytest tests/integration/test_mcp.py` to check signed requests and the local stdio client.
