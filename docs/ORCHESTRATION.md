# Analysis orchestration

Use `Orchestrator.run` for a question. The API and streaming endpoint share this entry point. It resolves session context and checks for sensitive terms before invoking the compiled LangGraph workflow. The compiled graph is for trusted internal state only. Never let an HTTP client supply graph state or document ownership.

## How a turn runs

- The supervisor routes greetings, clarifications and off-topic requests directly to the response. It sends other requests to SQL, document retrieval or both.
- For hybrid requests, `parallel=true` runs a database read and document lookup on separate state copies. The merge takes selected fields from each copy. Trace order reflects the merge order, so overlapping timings should not be added together.
- Validated sales reads can retry twice on timeout or a busy or locked SQLite database. Validation failures do not trigger a retry.
- After analytics, the verifier checks supported sales metrics against the question and returned rows. For account-owned documents it checks citation ownership and passage integrity. It rebuilds supported answers from evidence and suppresses downstream reports on verification failure.
- The decision step requires checked evidence. Forecast requests in chat distinguish historical data from predictive model output.

## Confirmation in the client

Send a question and session ID to `POST /api/analysis`. If the response contains an `approval_id`, ask the user to confirm. Repeat the same request with that ID and a boolean `approve`. Use false to cancel. Streaming clients receive the ID in the final event and submit the decision by POST.

The ID expires after five minutes and is single use. It is bound to the account, session and resolved question. Repeating the challenge replaces its previous ID. On HTTP 409, submit the question again and request a new confirmation. Pending and cancelled turns do not overwrite conversation history.

This is same-user confirmation for a short list of sensitive terms, including salary and credit card. It does not enforce data permissions or detect every sensitive request. Separate endpoints need their own access controls.

## Reading results

Inspect `execution_trace`, `retries`, `verification` and `corrected`. A correction means the verifier replaced the draft. A checked citation confirms its source but cannot guarantee relevance. A database result marked `query_only` has no supported metric check. A failed document lookup differs from a successful search with no evidence.

Completed turns provide follow-up context. Interrupted graphs cannot resume mid-step after a restart. Validate container builds, hosted providers and concurrency limits before production use.

## Local checks

Run against an isolated test database from the repository root.

```bash
python -m pytest tests/integration/test_supervisor.py -q
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate
```

## Compound questions

The planner recognizes a limited set of English and Hinglish task boundaries before scoring routes. A list or date range can contain “and” without starting a second request.

- “Show revenue for North and West separately and find budget in South.txt” sends the regional request to sales and only the budget question to retrieval. The filename does not select a sales region.
- “Read the report and quote its revenue” stays with the document.
- “Sales dikhao aur orders count karo” runs two independent reads in signed-in chat. The standalone intent classifier still requests clarification outside the authenticated supervisor.

The hybrid rule handles one independent sales read and one document lookup, in either order. It does not pass a result from one tool as an input to another. The existing permission, evidence and confirmation checks still apply. Run the compound routing tests with `python -m pytest tests/integration/test_compound_intent.py`.

## Local semantic fallback

Explicit instructions, task boundaries, named files and keyword rules take precedence. On a weak keyword match the planner can use local embeddings. It caches vectors for fixed examples for one model, then compares each new question with the closest example in each route. No query vectors are stored in that cache.

A match needs cosine similarity of at least 0.68. If the top two routes are less than 0.10 apart at that threshold, the planner requests clarification. Below the threshold or when embeddings are unavailable, the planner checks for document fields and requests missing details before considering a model fallback. The tool selection score for an accepted semantic match is its cosine similarity rounded to two decimals. This measures similarity, not the probability of a correct answer. Authorization, SQL validation and citation checks still run.

The sales compiler supports a limited set of Hinglish requests using “bikri”, including a named region, this month or previous months. Unknown modifiers require clarification. Ambiguous spending or income questions with no strong source signal also prompt for the intended metric.

Run the standard tests for deterministic routing checks. With local all-MiniLM-L6-v2 weights installed, run `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python -m tests.integration.eval_semantic` to evaluate 44 prompts both with and without indexed documents (88 routing decisions). This is a development regression set. It evaluates route choice only.

## Document routing and low confidence

An indexed file alone does not trigger retrieval. A named document, explicit source, semantic match or recognized field such as annual leave, refund terms or a contact number can select document search. Vague requests such as “Show the target” ask for a metric or source. With indexed files, otherwise unmatched questions stay local and receive an off-topic response. Without files, the existing optional model fallback remains available.

In authenticated chat, the supervisor clears any proposed tool plan scoring below 0.5 and asks for clarification before execution. Explicit document endpoints are separate. To retrieve a less common field that the planner misses, include the filename in the question.

## Regional revenue review

Ask “Find the highest revenue region, compare it with last year and check its target from the uploaded PDF.” You can name a PDF instead, for example “from goals.pdf”, or omit the target request. This is a bounded workflow for authenticated chat.

1. Rank regional revenue over all recorded dates. An incomplete or unverified ranking stops the workflow. A tie asks the user to choose a region.
2. Use the verified leader for a year-to-date comparison through today's date and the corresponding date last year. The result table and SQL describe the last verified database step. The answer separately identifies the all-time leader and total. If a period is missing, the change is unavailable.
3. For a target request, select the named indexed PDF or the only indexed PDF owned by this account. Multiple candidates require clarification before execution. Look for a standalone line such as “East revenue target INR 985400” in verified passages. The answer quotes that line and its page. It does not calculate target attainment. Multiple conflicting retrieved lines, OCR-only evidence or missing evidence leave the answer partial.

The workflow runs sequentially even when parallel mode is requested. Each read uses the existing MCP permission checks. A comparison with invalid evidence stops the PDF lookup. No document text is used to construct a database query. Run `python -m pytest tests/integration/test_regional_review.py` for the workflow checks.

## Choosing regional steps

Authenticated chat accepts these combinations of dependent tasks.

- “Show the lowest revenue region and list its top 3 products by revenue” ranks all recorded regional totals, then ranks products within the verified lowest region.
- “Compare West revenue with last year and check its target in goals.pdf” uses the named region directly and skips the regional ranking.
- “Find the highest revenue region and check its target from the uploaded PDF” skips the comparison.
- “Find the highest revenue region, compare it with last year, show its top 2 products and check its target in targets.pdf” runs all four steps.
- “Find the lowest revenue region without East in Q2 2025, count its orders and show its units sold” uses the same quarter and the verified region for both totals. Orders count sales rows. Units sum the quantity column.

A plan has at most four steps. Each operation can appear once. After regional ranking, choose from a comparison, a product ranking of 1–10 products by revenue, an order count, a unit total and a PDF target lookup. For orders and units, specify any period on the ranking and use “count its orders” or “show its units sold” without new filters. A named year-over-year comparison cannot supply a ranking for these two steps.

Read `tool_plan.steps` for the execution order and `tool_plan.outcomes` for the status of each operation. A verified ranking can coexist with a failed order count and a skipped unit total. A tie returns `clarify`. Missing evidence returns `no_evidence`. An incomplete comparison can be `partial`. Transient failures that exhaust retries return `unavailable`. The top-level verification describes the whole answer. Separate database reads can see different snapshots.

By default, product rankings cover all recorded dates and comparisons use matched year-to-date periods. The PDF lookup always runs after the database steps. The response exposes the requested operations in `tool_plan.steps` and actual reads in `execution_trace`. A missing PDF can leave a planned lookup without a tool call.

The answer preserves earlier verified summaries. The table shows the final verified SQL step, including all regional rows when ranking is the only database read. A verification failure stops subsequent reads. This planner supports the regional templates above and does not execute arbitrary instructions.

## Monitoring a regional review

Open **AI Audit Trail** on the Ask page. The regional summaries show the outcome, elapsed time and any retries for each planned operation. For example, an order count may show two retries and a temporary failure while the units read succeeds. A summary without a duration means no read was timed. A successful retry keeps its retry count and clears the failure reason.

For API clients, the response and final stream event include `tool_plan.read_metrics`, keyed by the same operations as `tool_plan.outcomes`. Each entry has `duration_ms`, `retries` and `reason`. The timer covers tool access, execution, retry delays and the child verification step. It excludes planning and final cross-checks. Summary entries use `kind=regional_summary`. Nested trace entries carry `operation` so that two sales reads can be distinguished. These timings overlap with the read duration and should not be added to it.

A missing PDF, an unmet dependency or a stopped workflow can leave `duration_ms` null. Reasons use fixed labels and exclude questions, SQL, filenames, rows and exception text. These measurements describe one answer. No persistent monitoring service is required.

## Cross-checks before returning a regional answer

For this sales schema, each order count measures sales rows and each row references one product. A region selected by a grouped revenue read has at least one sales row. For the same region and period, a count of zero or fewer sales rows than returned product groups signals conflicting reads. Lumina marks the conflicting steps with `inconsistent_reads`, removes their summaries and the result table, skips later steps and returns a partial answer. These checks catch specific contradictions across separate reads. They do not guarantee a single database snapshot.

A regional PDF lookup depends on sales access because its search uses the selected region. Lumina rechecks that access before the lookup and before releasing completed or partial sales answers. If access is lost or cannot be confirmed, the response is `unavailable`. Previously verified operations show `withheld`. The response excludes derived results, SQL and citations, and does not offer a pending PDF continuation.

Run `python -m pytest tests/integration/test_dynamic_review.py tests/integration/test_review_recovery.py` to check totals against raw records, conflicts in both step orders, access changes and simulated role-store outages.

## Regional workflow recovery

The SQL steps in one regional review share two automatic retries. Only a transient timeout or a busy or locked SQLite database qualifies. A retry repeats the failed read. It never restarts an earlier successful step. The last verified table stays available when retries run out. A later verified SQL read can replace it. A failed evidence check does not trigger a retry.

Read `tool_plan.depends_on` to see which earlier step each operation requires. Regional reads still run one at a time. The API default (`parallel=false`), an explicit “then” or “phir”, and plans starting with a named comparison keep a strict chain. An exhausted transient failure stops that chain.

With `parallel=true` and no explicit sequencing, independent follow-ups depend on the verified regional ranking. For example, ask “Find the highest revenue region, count its orders and show its units sold”. If counting orders times out after both retries, Lumina can still read units once for that region. The order count stays `unavailable`, the units can be `verified`, and the whole answer remains `partial`. The same rule allows an independent PDF lookup. The retry budget never resets during recovery.

A missing or tied ranking, invalid evidence, inconsistent totals or denied access stops later reads. Before recovery Lumina checks sales access again, including when the next read uses the region to search a PDF. Check these cases with `python -m pytest tests/integration/test_review_recovery.py`.

In a named chat session, reply to a pending PDF request with the exact filename, for example “Use goals.pdf”. The choice expires 30 minutes after the original request. An incorrect filename does not extend the deadline. A new unrelated request can replace the pending context.

- If multiple PDF files were available before the ranking, choosing one starts the original plan.
- If the sales analysis already finished, upload or select a suitable PDF and reply with its name. Lumina checks account access again and runs only the document step for the previously selected region. The follow-up returns the target evidence. The sales values remain in the earlier answer and are not refreshed.
- In a stateless or default session, include the filename in the original question. For fresh sales values, repeat the full request.

The continuation stores the request, start time and selected region in the existing account-scoped context. It does not use a saved result table as instructions.

## Exclusions before regional ranking

- “Find the highest revenue region without East and West, compare it with last year, show its top 2 products and check its target in targets.pdf”
- “South ko hata kar sabse kam revenue wala region aur uske top 3 products dikhao”

The first read ranks regions across all recorded dates after removing one or two distinct named regions. The response names the exclusions. Only a unique verified winner can supply the region for later steps. A failed ranking stops the review before product or document reads.

English ranking requests accept “without”, “excluding” or “leaving out” followed by names joined with “and”. The Hinglish pattern supports “sabse kam” and “sabse zyada” with a top product count from 1 to 10. Use “aur” between two region names. These patterns cover revenue rankings. English requests can include a calendar period as described below.

## Regional reviews for one calendar period

- “Find the highest revenue region in Q2 2025 without East and West, compare it with last year and show its top 3 products”
- “Show the lowest revenue region excluding North in February 2025 and compare it with last year”
- “Find the top region by revenue for 2025 and list its top 5 products”

Use a four-digit year, a quarter and year, or an English month and year. The ranking and product list use the requested period. The comparison keeps the selected region and compares that period with the same calendar period one year earlier. February includes leap day when present. Only completed periods support this comparison. For an ongoing year, omit the period to use the existing all-time ranking with a year-to-date comparison.

The verifier checks both SQL date ranges and year labels. The selected period total must also agree with the ranking before later reads can proceed. Missing prior records leave the change unavailable. An uploaded PDF target remains a quoted passage without a verified date match. Fiscal periods, arbitrary ranges and multiple ranking periods are unsupported.


## Independent sales tasks in signed-in chat

The supervisor accepts two or three distinct, self-contained sales questions.

- “Show revenue by region and count orders by month”
- “Show top 3 products by revenue in East in 2025 and count orders in West and show units in North”
- “West ki sales dikhao aur East ke orders count karo”

Each clause uses only its own filters. Repeat a region or period when it applies to more than one task. Supported measures include revenue, order count and units. English questions can group by region, month, category or year. Product rankings accept 1–10 products by revenue. Hinglish requests support simple totals and order counts with an optional named region.

Both analysis endpoints accept `parallel=true`. The Ask page already sends this flag. Explicit “then” and “phir” preserve sequential execution. The separate regional workflow handles supported questions that depend on an earlier result. Ambiguous references such as “show its orders” require clarification.

The planner checks the whole supported batch before reading. Each task uses its own authorized sales call, one transient retry at most, and a separate verification step. Results stay in question order. A failed task contributes no SQL or rows. The combined status is `partial` if some tasks pass and `unavailable` if all fail. Separate reads can see different snapshots if the underlying data changes during the request.

The combined answer appears in `analysis`. Read `task_results` in the JSON response or final stream event for individual questions, verification, SQL, summaries and result sets. Top-level SQL and rows stay empty because the columns can differ. Trace entries use one-based task numbers. Check behavior with `python -m pytest tests/integration/test_sales_tasks.py`.

### Separate regional requests

“Show West sales, show East sales” returns two totals. “West ki sales aur East ke orders batao” returns West revenue and an East order count. Explicit questions can also use an ampersand or separate sentences. A shorthand request needs a named region for each clause. For a single total, use “Show total revenue for West and East combined”.

Before dispatch, the planner checks each original clause against the proposed metric, region and calendar interval. After each read, the verifier checks the executed SQL and evidence. A lone aggregate cannot satisfy two region-specific requests for different measurements. If scope is ambiguous, repeat each action, metric, region and period explicitly.

Run the regression cases with `python -m pytest tests/integration/test_sales_tasks.py`. They cover the audit prompts, unexpected substitutions before dispatch, a direct read without chat planning, and separate failures after dispatch.
