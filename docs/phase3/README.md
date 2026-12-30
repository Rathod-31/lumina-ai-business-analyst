# Phase 3.1 — Private workspace read boundary

This is the first narrow increment of Phase 3, not a hosted release. The existing sample
entry point and legacy SQLite routes are unchanged. The private routes are absent unless
`WORKSPACE_READ_ENABLED=true` in `APP_ENV=staging` or `test`. Production enablement is
explicitly rejected. No real customer data should be uploaded in this increment.

## Request flow

1. FastAPI accepts an Authorization bearer token and calls Supabase Auth's user endpoint
   using a publishable API key. It accepts only a verified named account, not a legacy
   local account, anonymous sign-in, spoofed actor header or a query-string token.
2. It passes that same token to the fixed PostgREST functions in the `workspace_api`
   schema. No service-role key, arbitrary SQL, public sample fallback or LLM is used.
3. PostgreSQL evaluates the per-request identity and current membership through RLS
   before seeing a dataset or version. All three identifiers scope a read.
4. The application checks the response shape and matching workspace/dataset/version/region,
   sends monetary totals as decimal strings and returns no-store responses. Unavailable
   providers fail closed. There is no cached result to bypass a revocation.

| Private route | Result |
| --- | --- |
| GET /api/private/workspaces | Up to 100 active workspaces accessible to the named actor; truncation is explicit |
| GET /api/private/workspaces/{workspace_id}/datasets | Up to 100 visible dataset-version records, scoped to the selected workspace and owner |
| POST /api/private/workspaces/{workspace_id}/datasets/{dataset_id}/versions/{revision}/total | Fixed, checked-by-scope sum and row count; JSON body can contain an exact region or null for the whole version |

Use a body such as `{"region":"West"}`. A visible version with no matching rows returns
`"0.00"` and count zero. A missing or inaccessible version produces the same 404 response.
The amount is a unitless source-column total; it does not imply INR. Only explicitly selected
immutable versions are addressed. Version ingestion and write authorization are not implemented.

## Tests

Run `python -m pytest tests/unit/test_private_workspace.py -q` in the existing pinned test
environment. The HTTP tests simulate the Auth/Data API boundary; they do not assert provider
availability or actual hosted authentication. The disposable PostgreSQL 16 workflow independently
exercises the draft schema and invoker RPCs as the authenticated or anon role. It deliberately
uses identical dataset IDs, the same filename, different totals, two versions, no matching
rows, an unrelated member, missing/anonymous identity, revocation, expiry, deletion and denied
writes. The identity fixture is **test-only** and must never be applied to Supabase.

## Before enabling staging

- Review and generate the real migration separately; do not execute the disposable fixture.
  Expose only `workspace_api` in the staging Data API. Keep `workspace_private` unexposed,
  RLS enabled and routine grants restricted to authenticated users. Never expose a secret key.
- Use a dedicated Supabase project on the agreed free pilot budget; check real account capacity.
  Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` only for staging. Prefer short tokens;
  hosted session revocation behavior and real PostgREST calls must be tested with two named
  identities. Keep the gate off in production until an independent review.
- Connect the Next.js authenticated workspace in the next increment. Then implement a scoped
  writer, immutable raw-file storage, quota/retention, deletion, restore, and real server events.
  Do not send any file to a hosted service before the upload and isolation gates pass.
- Add pagination for larger workspace lists and measure warm/cold request latency, provider limits,
  and direct Data API resource limits before pilot rollout. The API caps records and returns no
  partial or approximate financial total.
  
References: [Data API security](https://supabase.com/docs/guides/api/securing-your-api),
[custom schemas](https://supabase.com/docs/guides/api/using-custom-schemas),
[anonymous identities](https://supabase.com/docs/guides/auth/auth-anonymous).
