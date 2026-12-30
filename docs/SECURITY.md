# Account access and deployment checklist

## Upgrade safely

Back up the system database, uploaded files and reports before upgrading. Keep the application private until named accounts and persistent storage are ready. The API creates the account_roles table alongside the existing users table. Existing account passwords remain unchanged. Tokens issued before this version require a fresh sign-in. The former shared guest and admin identities are disabled. Their stored data is not transferred to a new account.

Use the same system database and application environment for the API and operator commands. From the repository root, an operator with trusted host access can create accounts or assign a new role to an existing account.

```bash
python -m scripts.manage_account create workspace_owner admin
python -m scripts.manage_account create business_reader analyst
python -m scripts.manage_account assign business_reader member
```

Choose your own account names. Creation prompts for a password twice without echo. Use 3–96 characters for the account name and at least 12 password characters within the 72-byte bcrypt limit. The assign command changes authorization on subsequent requests. Verify the account holder before promoting any existing account.

| Role | Permissions |
| --- | --- |
| member | General chat, calculator, own documents, own saved answers and reports, evaluation checks |
| analyst | Member capabilities plus business schema, sales summaries, forecasting, customer analytics, anomaly detection, voice and simulation previews |
| admin | Analyst capabilities plus read-only SQL console, advanced report operations, graph, provider, governance, monitoring subroutes and metrics |

Ownership still applies to normal document and report downloads. Administrative access does not grant another account's download link. Revoking an analyst role does not erase previously saved output. The sales database is shared by authorized analysts. This role model does not provide tenant-specific row filtering.

## Environment

- Set APP_ENV to production or staging, DEBUG to false and JWT_SECRET to a private, randomly generated secret of at least 32 characters shared by all workers. Only HS256 is accepted. Keep secrets in the hosting platform's secret store. Changing the signing secret invalidates existing tokens.
- Production and staging disable public registration. Unassigned users start as members. Development and test allow explicit registration and default to analyst for sample-data compatibility. Use synthetic data in those modes. A missing development secret is generated per process, so restarting can require sign-in.
- CORS_ORIGINS defaults to same-origin use. Set a comma-separated list of exact trusted browser origins if needed. Wildcards are rejected. Use HTTPS and configure trusted proxy addresses before exposing the service.
- AUTH_RATE_LIMIT_PER_MIN defaults to 10 authentication attempts across both aliases per client address. API_RATE_LIMIT_PER_MIN defaults to 100. Each process maintains its own limits. Enforce shared quotas at the gateway for multiple workers.
- SQL_MAX_ROWS caps validated SQL results. SQL_QUERY_TIMEOUT_SECONDS sets a SQLite progress deadline. The business connector enables query-only mode. Lock waits and external operations may outlast the progress deadline. Use a read-only database mount where practical. Demo simulations only preview changes.

GET /api/auth/me returns the authenticated username and role. GET /api/auth/options reports registration availability. Attach a bearer token when fetching generated reports. Links are no longer public.

## Data handling

Request events include a request ID, route template, status, duration, a pseudonymous account identifier when available and the role on role-checked requests. Access logs omit query strings in the configured Uvicorn process. Check reverse proxy, provider and optional tracing logs independently. Protect and retain logs according to your deployment requirements.

Agent prompt masking covers common email addresses, long digit strings and labeled secrets. The same masking applies to evaluation question previews. These patterns can miss sensitive data or remove legitimate values. They do not redact original uploads, report files, chat snapshots or text returned to the authorized owner. Instruction filtering is a supplementary control. Browser tokens and local chat storage still require a trusted browser profile.

## Verification

Run the integration tests against a disposable checkout with sample data. Tests reset the sample sales database.

```bash
python -m pytest tests/integration/test_access.py -q
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate
```

Validate the hosting environment, TLS, external logging, data retention, live provider behavior, backups and concurrency separately before release.
