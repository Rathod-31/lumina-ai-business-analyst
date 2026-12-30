# Lumina SaaS readiness audit

Reviewed 30 December 2026. The current release decision is **hold private customer uploads on the public service**. The existing sample service can stay online while the authenticated workspace is developed.

## Recovery point

- GitHub source baseline [b220429](https://github.com/Rathod-31/lumina-ai-business-analyst/commit/b2204299d971d2207b615682981f03ca2150d6a6) matched the branch `backup/pre-saas-b220429` before work started. [Baseline CI](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/runs/52731290136) and the [sample browser workflow](https://github.com/Rathod-31/lumina-ai-business-analyst/actions/runs/52731290102) succeeded.
- Render reported the free service live at commit `d3c410904bbd4b3b4348ebc8e97c324d898735b7` on `release/portfolio` with automatic deployment disabled. Its separate entry point rebuilds synthetic data on startup. It accepts 18 predefined IDs.
- Rebuild the prior sample service with `demo/Dockerfile` at the deployed commit if rollback is needed. Verify sample mode, the regional totals and missing-evidence behavior. A Git branch protects code only. Before persisting any private data, test a database and object-store restore in a disposable workspace. See [recovery checklist](READINESS.md).

## Findings and release decisions

| Area | Observation | Required before rollout |
| --- | --- | --- |
| Accounts | Two local analysts used a disposable 1,000-row database. The second analyst could neither list nor fetch the first analyst's uploaded text file. Both saw the same five regional sales totals. | Separate organizations and dataset versions for every read. Test two organizations with different totals and identical filenames. |
| Forecasts | The model route reads a shared SQLite series. A constant 100 series produced 80 when the zero-error model competed with an 80 model. A single perfect model produced zero. | The weighting correction covers the arithmetic defect. Keep forecasting private until series selection is scoped by workspace and evaluated on representative time series. |
| Document search | A local text upload and a combined sales and budget answer passed. Readiness was degraded with full RAG offline. | Test PDF extraction, citations and provider failure independently. Do not equate the offline evaluation with hosted model quality. |
| Streaming | The Ask page posts for a completed response. Chat can use SSE. The current generator calls run_turn before splitting completed text into words. | Emit real stage progress while work runs. Test first event latency through the deployed proxy and verify cancellation stops server work. |
| Persistence | User metadata is in SQLite and evaluation history is in process memory. | Migrate to persistent workspace storage. Prove that saved results survive restarts and that deleted records disappear from search and caches. |

## Free infrastructure decision

Treat the zero-cost target as a limited personal portfolio pilot. Account quotas, provider access, latency and end-to-end capacity still require live checks. No paid fallback or automatic upgrade.

| Service | Published constraint | Design consequence |
| --- | --- | --- |
| [Vercel Hobby](https://vercel.com/legal/terms) | Personal or non-commercial use | Serve the portfolio UI. Reassess terms before commercial use. |
| [Render Free](https://render.com/docs/free) | 750 hours per workspace per month, idle sleep | Check shared capacity before adding services. Handle cold starts and keep durable data off the instance. |
| [Supabase Free](https://supabase.com/pricing) | 500 MB database and 1 GB file storage | Enforce tenant and global quotas before uploads. Include versions, indexes and embeddings in usage measurements. |
| [Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | 10,000 neurons per day on Free | Cap inference, test the chosen model and retain supported deterministic queries when the budget runs out. |

## Reproduce the checks

Follow [the test setup](TESTING.md) in a disposable checkout. The new tests use controlled model outputs. They test weighting and failure handling, not prediction quality on customer data.

```bash
python -m pytest tests/unit/test_ensemble_weights.py -q
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate --report results/eval.json
```

Use [the workspace design](WORKSPACE_DESIGN.md) for the next release checks.
