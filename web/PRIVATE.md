# Private workspace preview

Build the static Next.js client with NEXT_PUBLIC_SUPABASE_URL (HTTPS project origin),
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY (publishable only) and NEXT_PUBLIC_WORKSPACE_API
(HTTPS backend origin). Omit trailing slashes. Never put a secret key in this build.
Leave all three unset for local-only builds. The offline export keeps networking disabled.

Use /private with the staging API from docs/phase3. Configure the exact frontend origin
in CORS and the confirmation URL in Auth. Sign-up does not provision membership or datasets.
The operator must provision synthetic records for the test accounts. Sessions are memory-only.
Reload clears the browser session. Sign out requests local-scope revocation. Expired tokens
require fresh login. The private view lists up to 100 workspaces and versions and supports
exact-region totals. Access to previously rendered data is rechecked on the next read.

Run npm test, npm run offline, node checks/browser.mjs and npm run build from web.
Browser checks intercept every request and use two synthetic users. They cannot establish
hosted isolation. Before rollout repeat these scenarios with two verified accounts, real
PostgREST policies and the deployed FastAPI service. Also test revocation and deletion.
