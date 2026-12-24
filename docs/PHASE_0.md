# Lumina AI · Phase 0 baseline

24 December 2026 · Source commit [45b19ec](https://github.com/Rathod-31/lumina-ai-business-analyst/commit/45b19ecacd0f7e513bcfaeac47c7691efcb1fe01)

**Decision** — Preserve this revision as a development baseline. Production deployment remains on hold. No runtime code, dependency declarations, workflow definitions or tests were changed.

## Recovery

The [backup branch](https://github.com/Rathod-31/lumina-ai-business-analyst/tree/backup/lumina-v1) and develop started at the same commit as main. The [source ZIP](https://github.com/Rathod-31/lumina-ai-business-analyst/archive/45b19ecacd0f7e513bcfaeac47c7691efcb1fe01.zip) is pinned to that commit even if a branch later moves. The planned remote tag is still pending.

A separate source ZIP was assembled from GitHub blobs, extracted to an empty directory and checked against all **274** original blob IDs. The check covers file contents and paths. Use a Git clone for history and executable flags.

To restore in a fresh working directory without moving main, run the following commands.

```bash
git clone https://github.com/Rathod-31/lumina-ai-business-analyst.git lumina-restore
cd lumina-restore
git switch -c restore/phase0 45b19ecacd0f7e513bcfaeac47c7691efcb1fe01
git rev-parse HEAD
```

The printed SHA must equal `45b19ecacd0f7e513bcfaeac47c7691efcb1fe01`. The repository contains no tracked live database. A separate synthetic SQLite backup passed integrity and logical dump comparison. It has 1,000 sales, 50 customers, 20 products and 5 regions. No production data or runtime credentials were collected.

## Repeat the baseline

Use a disposable checkout. Both test commands **reset the sample SQLite database**. Do not connect this run to a real workspace or database. Run the evaluation separately even when pytest exits with a failure.

```bash
python -m pytest tests/unit tests/integration tests/agent_tests -q --tb=short
python -m tests.integration.run_eval_gate
```

The clean local run used Python 3.12.16 and 48 of the 57 pinned direct dependencies. The diagnostic set omitted LangChain, langchain-community, langchain-text-splitters, sentence-transformers, chromadb, ragas and the three OpenTelemetry packages. The clean environment passed pip check. This is a core baseline only. Docker and CI target Python 3.11. Neither a full Docker build nor live provider calls were verified.

## Observations

| Check | Result |
|---|---|
| Core Python compilation | Passed |
| Frontend | 17 JavaScript syntax checks passed. Landing and sign-in rendered locally without external assets. |
| Pytest | 10 passed, 1 failed on two local runs |
| Golden evaluation | 1/3 passed against a 66% threshold. This small mock-based suite tests routing, not overall model accuracy. |
| FastAPI | 77 paths, 79 operations in OpenAPI. Registration and authenticated requests worked. Only selected operations exercised. |
| SQL fallback | Region totals, average deal size and customer count matched independent SQL on synthetic data. |
| Analytics | RFM, anomaly detection and three-period ARIMA returned HTTP 200. Forecast quality was not scored. |
| Optional models | Prophet and churn returned 503. Prophet and XGBoost are absent from the direct requirements. |

## Reproduced defects and follow-up

1. **Indexing and health** — With embeddings unavailable, the upload returned indexed=true with zero chunks. The subsequent question failed to retrieve the supplied budget. Health reported ok with rag=false. Require explicit degraded state and distinguish upload from search readiness.
2. **Intent and evidence** — The North Q3 diagnosis went to analytics_focus and produced a number without an explanation. The integration assertion allows only sql_only, rag_only or both. The golden case expects both. A report-outlook question went to SQL. Test fixtures supply mock RAG. Review route semantics before changing assertions.
3. **Forecasting** — Chat returned historical revenue while the dedicated ARIMA endpoint returned future estimates. Remove fixed model scores and projection dates. Keep unmeasured evaluations unavailable.
4. **Isolation** — An unrelated geography question triggered sales retrieval. Validate routing, fail-closed SQL checks, authentication and document ownership before allowing real data.
5. **Release parity** — Check Docker packaging and the full dependency set on Python 3.11. The [existing CI run](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/runs/30527014753) failed. Its historical cause was not verified.

## Configuration and next checkpoint

Use `.env.example` as the variable inventory. Keep real credentials outside Git and container images. The default local business database is `sample_data/business.sqlite3`. Compose maps frontend port 80 and uses backend port 8000 internally. CI builds separate Dockerfiles under docker/. Test both paths before release.

Next checkpoint is Phase 1 foundation work on a separate branch. Repeat these checks and compare outputs before merging.
