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
