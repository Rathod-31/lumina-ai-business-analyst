# Private workspace design

Proposed implementation contract for the first two-customer pilot. The existing sample deployment remains separate. Nothing in this document enables public uploads.

## First successful session

A visitor uploads a small CSV into an isolated guest workspace, checks the inferred column types and confirms which column represents revenue. The visitor asks for totals by region, opens the supporting calculation, saves a chart and deletes the dataset. A signed-in user can return to saved work. A guest sees the expiration time and can delete the workspace early.

Use two fixtures with the same filename and column names. Workspace A has West revenue of 100 and 50. Workspace B has West revenue of 900. Assert 150 and 900 independently in chat, exports, saved dashboards, cached answers and follow-ups. A short series must not trigger a forecast.

## Boundaries and ownership

- Use a single FastAPI application and separate UI deployment. Authenticate every request, including guest sessions. Resolve the workspace through current membership before checking permissions. A client-supplied organization ID never grants access.
- Use PostgreSQL for membership and metadata. Use private storage for original files and canonical table versions. Restrict the application role with row policies. Keep elevated provisioning credentials outside the normal query path.
- Run only approved aggregates on a selected, immutable dataset version. Map user-confirmed column names to typed expressions. Apply resource limits and return a clarification when metric definitions or units conflict. Never expose the shared sample connection in a private workspace.
- Resolve retrieved passages and file downloads through the same membership checks. Send only necessary, permitted excerpts to an external model. Keep raw uploads, prompts, tokens and signed URLs out of routine telemetry.
- Separate sample, guest and registered data. Start with private objects. Explicit sharing requires an access grant. Recheck authorization on replay, background job completion and download.

## Relational model

Every workspace child has a non-null workspace ID. Use composite foreign keys to prevent references across workspaces. Include version and access scope in every derived result.

| Table group | Required keys and lifecycle |
| --- | --- |
| organizations, workspaces, memberships | One organization per workspace. Unique membership per workspace and identity. Store role, state and guest expiry. |
| datasets, dataset_versions | Unique version number per dataset. Store checksum, object key, schema, units, validation status and row count. Preserve original bytes until deletion. |
| documents, passages | Attach document version, page and excerpt provenance to each indexed passage. Filter by authorization before ranking. |
| conversations, messages, analysis_runs | Bind each run to the requesting user, conversation, dataset versions, metric definitions and a unique client request ID. |
| run_events, evaluations | Unique sequence per run. Record stage timing, verification outcome and evidence references. Keep benchmark metrics separate from live checks. |
| dashboards, reports, forecast_runs | Link to immutable sources and run ID. Record assumptions, validation period and forecast errors. |
| jobs, usage_records, audit_events | Track retries, resource reservations and access decisions. Expire abandoned jobs. Omit raw business content. |

Deletion immediately revokes access, invalidates cached results and queues removal of dependent files, vectors and generated outputs. Retry failed cleanup and expose its status. A restore must reapply deletion records before reopening access.

## Live response protocol

1. Submit the question in the body of POST /runs with an idempotency key. Return the run ID after authorization and quota checks.
2. Stream GET /runs/{id}/events through authenticated fetch. Use ordered event IDs and resume after the last received ID. Never place questions or credentials in query strings.
3. Send a start event, then stage changes from actual work. Keep-alives signal connection health only. Display elapsed time for long tasks without fabricated percentages.
4. Show checked results and citations as soon as ready. Stream only verified text segments. Buffer numerical claims until checked. Preserve Markdown, line breaks and spaces. A missing source produces an explicit insufficient-evidence result.
5. POST /runs/{id}/cancel is idempotent. Signal the worker, stop new calls, discard late output and release reservations. Each run ends once as completed, cancelled or failed.

## Acceptance checks

- Prove isolation using both identities, overlapping filenames and revoked membership. Repeat through cache hits, export links, search, event replay, cancellation and background tasks.
- Interrupt a running query, reconnect and verify no repeated text, duplicated provider charge or lost terminal event. Measure warm and cold paths separately. Initial targets are UI feedback under 300 ms and first server progress within one second on a warm service.
- Record p50 and p95 latency, memory, failures and inference units per successful run. Check query-only behavior during model outages. Refuse excess work before spending beyond the free budget.
- Test restart, recovery and deletion in a disposable environment. Roll back to the sample service if workspace isolation, data recovery or evidence checks fail. Preserve the private store for controlled recovery.
