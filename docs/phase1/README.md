# Phase 1 · Lumina private workspace pilot

**Decision on 30 December 2026** — Keep the public sample isolated. Build the first end-to-end flow around one private CSV, one checked calculation and a downloadable result. Enable external uploads only after a separate staging environment passes the release checks below.

## User journey and acceptance

1. Choose a temporary guest session or a signed-in workspace. Show expiry or retention before upload. Never open an existing customer's workspace by default.
2. Upload a small CSV. Show column types, duplicate and missing-value counts, currency and a preview. Keep the original file immutable. Confirm the amount column, final order status and whether rows represent orders or line items.
3. Ask “West ki total sales kitni hai?” Display real server progress, the checked amount, included row count, active filters and data version. Preserve the exact calculation when opening a chart or exporting.
4. Stop an in-flight request, reconnect and refresh. Never double-charge or replay the answer twice. Signed-in users can return to saved work. Guests lose access after expiry.
5. Delete a dataset. Revoke reads immediately and track asynchronous removal of raw files, derived rows, embeddings, caches, exports and backups according to the retention policy.

## System boundaries

```mermaid
flowchart TD
  UI[Next.js on Vercel] --> API[FastAPI on Render]
  UI --> Auth[Supabase Auth]
  API --> DB[PostgreSQL policies]
  API --> Store[Private storage]
  API --> Calc[Typed calculations]
  API --> Model[Optional Workers AI]
  Calc --> Verify[Evidence checks]
  Model --> Verify
  Verify --> API
```

Use [the protocol and data model](../WORKSPACE_DESIGN.md) for run IDs, authorization and stream recovery. Host only the client shell on Vercel. Send queries to FastAPI, validate the identity and current membership there, then scope every read. The first pilot uses one service process and a bounded work queue. Keep one heavy task active until a load test demonstrates headroom. Defer a separate worker service.

The server creates a short-lived upload grant for a randomized path bound to the user, workspace and dataset version. Revalidate file type, byte count and ownership before parsing. Reject unexpected formats and oversized decompressed inputs. Keep external inference off until data handling and account limits are verified. SQL aggregates remain usable without a model. Never send a raw workbook to an LLM by default.

## What the PostgreSQL check proves

The [contract](contract.sql) runs inside a disposable PostgreSQL 16 transaction. The CI [fixture](fixture.sql) simulates identity locally. It cannot authenticate a real user. Neither the fixture nor its session variable belongs in production. The runtime test role has SELECT access only and cannot bypass row policies. Provisioning and writes require a separate reviewed path.

| Scenario in [checks.sql](checks.sql) | Required result |
| --- | --- |
| Same filename, dataset ID, run ID and request ID in A and B | A sees 150 from two rows. B sees 900 from one. |
| Missing identity or another member of A | No private datasets, versions, sales, runs or outputs |
| Revoke A, expire B, restore B, soft-delete B | A loses access. B loses, regains and finally loses access. |
| Read saved answer, dashboard, report, evaluation, event and cache rows | Only the expected workspace marker is visible |
| Change a dataset as reader, insert a version without a parent or duplicate a request | Database rejects the operation |

The stored output markers represent metadata. The test does not exercise an actual browser cache, PDF exporter, Supabase Storage, hosted authentication, the legacy SQLite connection or application-level sharing. A user with multiple active memberships still requires explicit workspace selection on every request. Never run the application as a table owner or a privileged service role.

## Budget and operating limits

The existing Render **sample** service returned 17 one-minute observations from 10:20 to 10:40 UTC on 30 December 2026. The highest reported memory observation was about 131 MiB against 512 MiB. CPU limit was 0.15 CPU. This is a sizing reference only. Measure private uploads, peak memory, concurrency, model calls and cold starts separately.

| Provider | Decision and remaining evidence |
| --- | --- |
| [Vercel Hobby](https://vercel.com/legal/terms) | Personal, non-commercial portfolio only. Check team eligibility and preview limits before publishing. |
| [Render Free](https://render.com/docs/free) | 750 monthly hours shared per workspace. Confirm remaining usage before adding another service. Keep the existing sample until cutover. |
| [Supabase](https://supabase.com/pricing) | 500 MB database and 1 GB file storage on Free. Check actual project slots, egress and existing usage. Budget metadata separately from objects. |
| [Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | Free allowance of 10,000 neurons per day. Measure actual per-run usage before setting user quotas. No automatic paid fallback. |

Initial engineering limits for testing are 2 MiB per CSV, 10,000 rows and 50 columns. Reject excess input before analysis. At 100 such files the raw allocation is 200 MiB. Originals plus one normalized copy capped at 2 MiB each would consume up to 400 MiB before reports and temporary objects. Enforce an aggregate byte budget and reserve space before granting uploads. These are provisional caps, not a capacity guarantee.

## Release checks and ownership

- **Frontend** measures click-to-feedback under 300 ms and displays the real stage, retry and cancellation state. Report warm and cold times separately.
- **API** tests two verified identities, changing workspace membership, repeated requests, reconnect and cancellation through the deployed proxy. Target a first progress event under one second on warm runs.
- **Data layer** repeats the SQL cases through the actual API and storage policies, including a guessed object ID, expired download, two revisions and a stale cache. Verify writer permissions independently. Test guest cleanup and restore in staging.
- **Operations** checks quota alerts, a disabled AI provider, recovery after restart and redacted logs. Keep the previous release available. On isolation failure disable private access and revert to the sample service while preserving evidence.

Reference documentation includes [PostgreSQL row policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) and [Supabase row-level security](https://supabase.com/docs/guides/database/postgres/row-level-security). The release criteria remain open until tested on the integrated stack.
