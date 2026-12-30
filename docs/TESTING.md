# Regression, evaluation and load checks

Run these commands from the repository root in a fresh Linux x86-64 virtual environment. The historical test lock filename refers to Python 3.11. The same dependencies are exercised on Python 3.11 and 3.12.

```bash
python -m pip install -r requirements/test-linux-py311.lock
python -m pip check
python -m pytest tests/unit tests/integration tests/agent_tests -q --tb=short --junitxml=results/tests.xml
python -m tests.integration.run_eval_gate --report results/eval.json
python -m tests.ci_summary
```

The regression suite and evaluation gate each assign fresh temporary paths before importing application settings. Run each command in a separate process. The standard suite seeds only its temporary SQLite database. The system database, documents and reports use a separate storage directory in that same temporary workspace. Four top-level demonstration scripts perform work during import and are excluded from normal pytest collection. Run provider demos explicitly with synthetic data only.

In ordinary application use, LUMINA_STORAGE_DIR defaults to the existing storage directory. Use an absolute path if overriding it, and configure the same directory for the API and account management commands. An empty directory starts with a new account database. This setting does not move existing data. The sales database is selected separately by SQLITE_URL.

## GitHub Actions

Pushes and pull requests targeting develop, main and master run both Python jobs. A failure in one version does not cancel the other. Evaluation runs after a failed test step if installation succeeded. Inspect the job summary first, then the JUnit XML and evaluation JSON in the version-specific artifact. Reports are retained for seven days. A missing report, nonzero test exit or failed evaluation fails the job. The routing smoke threshold and the stricter multi-turn evaluation are described in [Evaluation](EVALUATION.md).

The existing image builds remain gated on both Python jobs for main and master. Develop runs the regression and evaluation jobs only. The separate feature-branch container validation workflow keeps its own path filters. These checks do not deploy, merge or change branch protection.

## Short authenticated load check

Use a dedicated test instance with synthetic sales. Provision a test analyst account as described in [Security](SECURITY.md) and confirm that the account can query sales. Use a separate Locust environment. The following Bash example runs two virtual users against a loopback service.

```bash
python -m pip install locust==2.48.0
read -rp 'Synthetic analyst name: ' LUMINA_LOAD_USER
read -rsp 'Synthetic analyst password: ' LUMINA_LOAD_PASSWORD
echo
export LUMINA_LOAD_USER LUMINA_LOAD_PASSWORD
python -m locust -f tests/load_tests/locustfile.py --headless --host http://127.0.0.1:8000 -u 2 -r 1 -t 15s --only-summary
unset LUMINA_LOAD_USER LUMINA_LOAD_PASSWORD
```

Each virtual user logs in once and requests regional revenue before starting the regular task mix. The run fails on any recorded request failure or zero successful analyses. A successful analysis requires a verified SQL answer with at least one region, unique region names, numeric totals and a matching row count. Independent numeric accuracy is tested in the regression suite. A successful health request alone cannot pass this check.

This is a smoke test for a single process with a shared synthetic identity. Keep the request rate within the service's authentication and API limits. Use HTTPS for non-loopback hosts. Keep credentials out of the repository, command arguments and reports. The command does not register users, modify sales or invoke a hosted model. Analysis requests can create test session history.

## Repeatable analysis benchmark on Linux

From the repository root in a Python environment with the test dependencies installed, run the following command. It starts one disposable Uvicorn worker on a random loopback port and uses a temporary system database, generated sales and eight synthetic analyst accounts. It accepts no external target or real login credentials.

```bash
python -m scripts.benchmark_analysis
```

The benchmark logs in once per account and warms both queries before timing. Each batch sends 48 requests divided evenly among 1, 4 or 8 clients, with one outstanding request per client. The worker alone uses a limit of 1,000 requests per minute because all clients share a loopback IP. The application default remains 100. There is no think time or automatic client retry.

- Regional revenue must match totals calculated in Python from the 1,000 raw sales rows.
- The workflow must verify the revenue leader, order count and units sold for that region. The benchmark checks the answer, table and operation statuses. A wrong answer, unexpected model call, HTTP error or timeout fails the run.
- JSON lines report response counts, throughput, nearest-rank p50 and p95 in milliseconds and process CPU seconds divided by elapsed seconds. One CPU core means one fully busy logical CPU. Timings exclude client-side answer checks. Throughput includes them.
- The worker's resident memory is shown in MiB at the start, sampled peak and end of each batch. Sampling every 25 ms can miss brief peaks. File descriptors are counted at batch boundaries and again one second after clients close.

Use repeated fresh runs on the same machine. The benchmark excludes browser rendering, TLS, the reverse proxy, hosted model latency and document retrieval. Readiness can be degraded with the lightweight test dependencies because RAG is absent. Check the reported components before comparing runs.

### Phase 6.2 measurements

Three fresh Python 3.12.16 workers ran consecutively on the same Linux host with the test dependencies. All 864 timed answers matched the synthetic records. Each row below shows the median of three batch statistics, except RSS, which shows the highest observed sample. The p95 values are medians of per-run p95s.

| Query | Clients | Requests/s | p50 ms | p95 ms | CPU cores | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Regional revenue | 1 | 14.33 | 67.72 | 75.91 | 0.39 | 191.9 |
| Regional revenue | 4 | 39.67 | 95.50 | 132.36 | 1.06 | 196.8 |
| Regional revenue | 8 | 32.15 | 224.86 | 344.00 | 1.26 | 203.1 |
| Three-step workflow | 1 | 10.81 | 91.76 | 104.40 | 0.53 | 192.0 |
| Three-step workflow | 4 | 16.61 | 223.81 | 412.67 | 1.19 | 198.0 |
| Three-step workflow | 8 | 14.59 | 527.29 | 651.95 | 1.37 | 204.2 |

Four clients produced the highest throughput among the tested levels for both workloads. With eight clients the workflow p95 ranged from 628 to 723 ms. After clients disconnected, worker RSS was 203.9–204.2 MiB with 17–18 open file descriptors. A longer run would be needed to evaluate memory growth. RAG was offline, so readiness reported degraded throughout. Repeat with the intended deployment stack, request limits and representative data before setting a capacity target.

### Phase 6.3 role lookup profile

In an isolated worker with synthetic sales, a trace of SQLite statements for one authenticated request of each kind showed the following counts. Counts include system database activity only. A CREATE statement here includes an idempotent schema check on an existing table.

| Request | Connections before → after | CREATE statements before → after | Role reads before → after |
| --- | ---: | ---: | ---: |
| Regional revenue | 14 → 10 | 52 → 20 | 4 → 4 |
| Three-step workflow | 32 → 19 | 124 → 20 | 13 → 13 |

The system database module initializes the schema at import. Role checks use a fresh read-only connection and read the current assignment every time. A role lookup alone cannot recreate a missing database. Other operations such as session management still initialize storage independently.

Use the analysis benchmark above for timing comparisons. Alternate versions across fresh processes and keep regression tests off the benchmark host while measuring. Use the same test dependencies, seed, query order and concurrency levels. The container check also changes the synthetic account's role and checks the same token before and after revocation on both starts.

### Phase 7.2 mixed traffic

Run `python -m scripts.benchmark_analysis --mixed` three times consecutively on an otherwise idle Linux host. Each run starts a fresh single-worker API with disposable data. Login, upload and warm-up happen before timing. The isolated worker allows 16 logins and 1,000 API requests per minute from the shared loopback address. Application defaults remain unchanged.

Each batch includes 32 requests each for regional revenue, a three-step sales workflow, private text retrieval and a combined sales and document answer. Every analyst uploads a different budget with the same filename and uses the same session labels as peers. Checks compare sales results with independent calculations, match the document ID, page, passage and displayed excerpt, and reject another account's exact synthetic passage anywhere in the response. These checks cover the test cases only.

All 1,920 timed responses passed across three Python 3.12 runs with the test dependencies. Values are medians of batch statistics except peak resident memory, which is the maximum sample. Each client waits for its response before sending another request.

| Clients | Requests/s | p50 ms | p95 ms | p99 ms | CPU cores | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 12.31 | 75.70 | 107.86 | 148.91 | 0.45 | 192.5 |
| 4 | 27.70 | 139.50 | 207.50 | 255.85 | 1.13 | 198.4 |
| 8 | 23.94 | 312.20 | 507.03 | 561.88 | 1.29 | 205.1 |
| 16 | 22.67 | 525.48 | 1527.66 | 2215.52 | 1.29 | 217.4 |
| 4 (repeat) | 27.09 | 137.87 | 220.37 | 243.81 | 1.14 | 217.6 |

Four concurrent requests gave the highest throughput among these levels. At 16 clients the three p95 measurements ranged from 1.52 to 1.54 seconds. Returning to four clients brought p95 back to 220 ms. One second after all clients closed, RSS remained at 217.5–217.6 MiB with 17–18 open file descriptors. A longer soak test is needed to assess memory growth.

The worker reported degraded readiness because the full RAG pipeline was offline. Uploaded text retrieval still ran through the scoped document index. Measurements exclude hosted models, browser rendering, OCR, TLS and the reverse proxy. Repeat on the intended deployment stack before setting production limits.
