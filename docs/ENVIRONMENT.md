# Lumina dependency setup · Phase 1.1

Use a fresh environment. The reference platform is CPython 3.11 on Linux x86-64 with libgomp1. Use a disposable checkout for regression tests. Both the test suite and evaluation script reset sample_data/business.sqlite3.

## Quick verification on Linux x86-64

The smaller lock includes the test runner, analytics and worker packages. No model downloads or service credentials are required for these checks.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/test-linux-py311.lock
python -m pip check
python -m scripts.check_environment --analytics --worker
```

For full CPU dependencies including tests, choose a fresh Python 3.11 environment. Install the CPU wheel from the PyTorch index first. The lock then supplies its dependencies from the standard package index.

```bash
python -m pip install --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.8.0+cpu
python -m pip install -r requirements/full-linux-cpu-py311.lock
python -m pip check
python -m scripts.check_environment --full
```

Alternatively use uv pip sync --torch-backend cpu requirements/full-linux-cpu-py311.lock inside a new activated environment. Sync removes unrelated packages. The full check verifies imports and stores a test vector in a temporary Chroma collection. It does not download model weights or call an LLM. Required for real document answers are compatible embedding and reranking models, a working generation provider and a successful indexing check.

## Select an installation

Use python -m pip install -r followed by the desired file. Combine profiles in one command with repeated -r flags. The portable input files permit platform-dependent transitive packages. The two Linux locks pin transitive versions for repeat runs.

| File | Scope |
|---|---|
| requirements/core.txt | Core API, SQLite, data analysis, reporting, DOCX and provider clients |
| requirements/dev.txt | Core plus pinned pytest and pytest-asyncio |
| requirements/analytics.txt | Core plus Prophet, CmdStanPy and XGBoost. Linux x86-64 uses the CPU wheel. |
| requirements/worker.txt | Core plus Celery and Redis client. A running broker is separate. |
| requirements/rag.txt | Core plus sentence transformers, Torch and Chroma |
| requirements/evaluation.txt | RAG plus RAGAS, datasets, PyArrow, NLTK and LangChain |
| requirements/tracing.txt | Optional OpenTelemetry packages only |
| requirements.txt | Application runtime including analytics, evaluation, tracing and workers. Add dev.txt for tests. |

## Rebuild locks

Run on Linux x86-64 with Python 3.11. Review the diff and test a fresh installation before committing.

```bash
uv pip compile --python 3.11 --no-header --no-annotate requirements/dev.txt requirements/analytics.txt requirements/worker.txt -o requirements/test-linux-py311.lock
uv pip compile --python 3.11 --torch-backend cpu --no-header --no-annotate requirements.txt requirements/dev.txt -o requirements/full-linux-cpu-py311.lock
```

## Verification boundary

The previous LangSmith pin was withdrawn. Prophet failed at runtime with CmdStanPy 2.0. PyArrow 27 failed with the project's NumPy 1.26. RAGAS imported a BLEU metric that needed NLTK. These regressions explain the explicit compatibility pins and executable smoke checks.

In a disposable copy run the following separately. The Phase 0 baseline had one failing integration assertion for analytics_focus and a golden evaluation result of 1/3. Keep both visible until routing is addressed. Package health alone cannot establish correct answers.

```bash
python -m pytest tests/unit tests/integration tests/agent_tests -q --tb=short
python -m tests.integration.run_eval_gate
```

This change does not enable MCP or LangGraph, change application behavior in source, certify production security or deploy anything. Keep credentials out of build contexts. The original root Dockerfile copies .env into the image. Do not build with real secrets until configuration handling is addressed.
