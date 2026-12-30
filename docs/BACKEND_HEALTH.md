# Backend health and startup

Run the API from the project root using the [environment setup](ENVIRONMENT.md).

```sh
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
curl -i http://127.0.0.1:8000/live
curl -i http://127.0.0.1:8000/ready
```

Use `GET /live` to check whether the server responds. Use `GET /ready` or `GET /health` to decide whether to send traffic. The legacy `HEAD /health` returns the same status code.

| HTTP | Status | Meaning |
| --- | --- | --- |
| 200 | ok | Core probes passed, at least one sales row exists and a local embedding provider and collection are available. |
| 200 | degraded | Core probes passed. Inspect business_data and rag before relying on sales or document answers. |
| 503 | unavailable | Check the configured business schema, system tables, writable storage and orchestrator initialization. |

Probes do not call hosted models. Even a healthy local collection can be empty. Verify retrieval with a known document before enabling document workflows. Use the response header `X-Request-ID` to locate a request in the API logs.

## Configuration

- For production set `APP_ENV=production`, `DEBUG=false` and inject a unique, private `JWT_SECRET` of at least 32 characters. Changing the secret invalidates existing tokens.
- Use a file-backed SQLite URL. The default sample database initializes missing tables without seeding sales or resetting data. A custom database must already exist and contain the expected tables.
- Provide persistent writable storage for application data. Back up existing databases before changing paths.

## Local verification for Phase 1.2

Run tests in a disposable checkout with synthetic data. The test setup can replace sample data.

```sh
python -m scripts.check_packaging
python -m pytest tests/unit/test_runtime.py -q
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate
```

Both Python 3.11 environments passed all 14 new tests. The combined suite had 24 passes and the existing routing failure. The routing evaluation remained at 1/3. A local Uvicorn run returned degraded for empty sales with offline embeddings and unavailable for a missing custom database. Liveness stayed at HTTP 200 in both cases.

The release gate remains open. Document retrieval failed offline. Docker image builds and live provider calls were not verified.
