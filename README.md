# Lumina AI · Business Analyst

[**Open the live demo**](https://lumina-analyst-r31.onrender.com/) · [Run locally](#run-locally) · [Architecture](#architecture) · [Test results](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/workflows/ci.yml)

Did the West region meet its budget? Sales records tell you what customers spent. A planning document tells you what the team expected. Lumina reads both, shows the figures side by side and flags a missing currency or reporting period before calculating a variance.

[![Regression and evaluation](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/workflows/ci.yml)
[![Portfolio demo](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/workflows/demo.yml/badge.svg?branch=main)](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/workflows/demo.yml)

[![Lumina revenue explorer with regional totals and comparison bars](docs/images/explorer.webp)](https://lumina-analyst-r31.onrender.com/)

## Try it in a minute

The [public demo](https://lumina-analyst-r31.onrender.com/) runs 18 guided analyses against 1,000 synthetic sales records and two sample documents. No account or API key is required. The free Render service may take a minute to wake up after inactivity.

| Try this | What to check |
| --- | --- |
| Switch revenue to order count, then group by quarter | Expand the evidence panel to inspect the SQL behind the chart. |
| Compare West revenue with budget | See why Lumina withholds a variance against the ₹35 lakh target in `West.txt` when the currency and period are unconfirmed. |
| Ask for the travel allowance, then the parking code | The policy gives a ₹4,300 monthly allowance. The missing code produces **No evidence**. |
| Select “Har region ke top 2 products dikhao” | Check how the products rank within each region. |

<details>
<summary>View the budget comparison and mobile layout</summary>

![Budget comparison with a cited target](docs/images/comparison.webp)

<img src="docs/images/mobile.webp" width="340" alt="Mobile view of the regional revenue explorer">

</details>

## Architecture

The FastAPI application passes a question and its authorized context to a LangGraph workflow. The planner selects a database query, a document lookup or both. For a combined question, each branch retrieves its own evidence before the answer is assembled.

```mermaid
flowchart TD
    A[Question] --> B[Planner]
    B --> C[Validated SQL]
    B --> D[Document retrieval]
    C --> E[Sales rows]
    D --> F[Cited passages]
    E --> G[Evidence checks]
    F --> G
    G --> H[Answer with sources]
    G --> I[Insufficient evidence]
```

- **Sales analytics** uses validated SQL for supported metrics, groupings and rankings. The verifier checks the question against the returned rows.
- **Document search** scopes retrieval to the account and checks citations against stored passages. Missing evidence can prevent an answer.
- **Deployment** separates the public demo from the full application. The demo accepts only predefined question IDs and rebuilds its temporary SQLite data at startup. Private uploads, account management and external model calls are outside the demo.

Explore the [orchestrator](graph/orchestrator.py), [SQL safeguards](database/sql_safety.py), [document search](docs/DOCUMENT_SEARCH.md) and [MCP integration](docs/MCP.md).

## Run locally

With Git and Docker installed, run the same sample application used for the public demo.

```bash
git clone https://github.com/Rathod-31/lumina-ai-business-analyst.git
cd lumina-ai-business-analyst
docker build -f demo/Dockerfile -t lumina-demo .
docker run --rm -p 127.0.0.1:10000:10000 lumina-demo
```

Open [localhost:10000](http://127.0.0.1:10000/). The [health endpoint](http://127.0.0.1:10000/health) reports sample mode and the number of questions.

For the **full application**, review [account setup](docs/SECURITY.md) and the [deployment checklist](docs/READINESS.md) before connecting private data. Use persistent storage, a dedicated signing secret and one worker for the SQLite configuration. Validate any model providers separately.

## Testing

The main CI workflow runs regression tests and routing evaluations on Python 3.11 and 3.12 before building the API, frontend and worker images. A [browser test](demo/check_ui.py) exercises the demo in Chrome at desktop and mobile widths.

In a clean Linux x86-64 virtual environment, run the following commands from the repository root.

```bash
python -m pip install -r requirements/test-linux-py311.lock
python -m pip check
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate --report results/eval.json
```

See [test methodology](docs/TESTING.md), [evaluation cases](docs/EVALUATION.md), [sales accuracy](docs/SALES_ACCURACY.md) and [workflow behavior](docs/ORCHESTRATION.md) for coverage and limitations.

---

Built by [Bharat Rathod](https://github.com/Rathod-31) · MIT License
