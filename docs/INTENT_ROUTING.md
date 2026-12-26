# Conversation and intent routing

The analysis API and streaming endpoint share a turn handler. Use an authenticated account and a distinct session ID for each chat. Ask AI supplies one automatically.

| Try this | Expected behavior |
| --- | --- |
| What is revenue? | Explain the term without accessing sales rows |
| Show total revenue by region | Query SQLite |
| Ab product-wise? | Reuse the sales metric and group by product |
| By product? in a new session | Ask for a metric, then accept a reply like total sales |
| What is its deadline? | Reuse one recently cited file only if its ID still matches |
| Show revenue by region and find budget in target.txt | Run a database task and a separate document lookup |
| Forecast sales and summarize the file | Ask which task to prioritize |
| Compare them | Request more detail |

## Decision process

Conversation rules handle greetings and a short English and Hinglish business glossary. Some other concept explanations need the configured model. Off-topic questions can receive a scope redirect. The direct general chat endpoint returns 503 if a requested explanation needs a missing provider.

Explicit source, metric and forecast signals come before optional semantic matching. For weak signals a loaded local embedding provider compares the question with two examples per data route. The best cosine score must reach 0.68 and exceed the runner-up by 0.10. These are initial heuristics. A tie, invalid vector or unavailable model falls back to scoped document search if files exist, otherwise to a configured classifier or a redirect.

The planner supports one database clause plus one document clause. It can request clarification for competing tasks. It does not implement arbitrary task decomposition. An unsupported SQL fallback no longer returns unrelated recent rows.

## Context boundaries

Only the last turn in the same account and named session can supply context, for up to 30 minutes. The default session skips follow-up resolution. The response includes context_used and resolved_question. The expiry limits reuse. It does not erase stored conversations. Concurrent turns in the same session can overwrite one another.

The browser now separates saved conversations by account. Previous unscoped browser history is not automatically imported. Use a private browser profile on shared devices. This change does not audit report downloads or other unrelated endpoints.

## Reproduce the offline checks

Use a disposable checkout for pytest because the seed fixture resets the sample database.

```sh
python -m tests.integration.eval_intents
python -m tests.integration.eval_intents --audit
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate
```

| Hand-labeled set | First run | After corrections |
| --- | ---: | ---: |
| Initial regression set | 105/120 | 120/120 |
| Additional audit | 18/28 | 28/28 |

Both sets were used for tuning. They measure offline route selection and cannot estimate accuracy on unseen requests. These checks do not evaluate forecast quality or verify every SQL result. The semantic margin test uses synthetic vectors. Validate thresholds with an installed model and independently collected questions before release.
