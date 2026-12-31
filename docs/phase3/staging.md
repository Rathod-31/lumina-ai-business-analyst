# Lumina staging preview

Use the Phase 3 branch and a separate free Render Python service. Keep automatic deploys off. No production service or database is needed. The build serves the static Next.js export and the private FastAPI routes on one HTTPS origin. No legacy endpoints are mounted.

- Select Node 22.18+ (22.x) and Python 3.12. Set APP_ENV=staging and WORKSPACE_READ_ENABLED=true.
- Set SUPABASE_URL to the staging project origin and SUPABASE_PUBLISHABLE_KEY to its browser-safe key. Never put an admin key, token or password in the build. Render supplies RENDER_EXTERNAL_URL.
- Build with `bash staging/build.sh`. Start with `python -m uvicorn api.staging:create_app --factory --host 0.0.0.0 --port "$PORT" --no-access-log`. Set the health path to /healthz.
- The staging build omits the registration button. Separately restrict registration in Supabase Auth for an invitation-only test. Keep anonymous logins off. Use only workspace_api for the Data API. Never run test_fixture.sql on hosted Supabase.
- Rebuild after changing the project URL or publishable key. The UI uses the assigned Render origin. For a rollback suspend this preview and remove staging access. Do not change production.

## Acceptance checks

Run `python staging/test_bridge.py` after installing staging/requirements.txt. This runs the real TypeScript client and HTTP server locally with simulated Supabase responses. It does not verify real credentials or RLS.

Before any release, test /private using two distinct confirmed staging accounts and synthetic sales. Check both totals and cross-account denials, revoke a membership, refresh and confirm access disappears. Check sign-out, expiration and reloading. Check /api/private/workspaces without a token returns 401 with no-store. Health alone does not verify authentication. Do not upload customer files.
