# Reliability checks

## Run the offline gate

From the repository root with the test dependencies installed, run

```bash
python -m tests.integration.run_eval_gate
```

The command runs the original three routing smoke cases in a temporary database and then a stricter 22-turn evaluation. The last line is JSON. The command exits unsuccessfully if the legacy threshold fails, any new check fails or the run raises an error. To run the 22 turns alone, use `python -m tests.integration.eval_reliability`.

The evaluation uses small, synthetic fixtures, the LangGraph workflow, actual in-memory MCP calls, SQLite, full-text document search and the conversation summarizer. It does not call a hosted model. The simulated account must be allowed to use the three MCP tools. The suite runs separately from production data.

| Check | What passes |
| --- | --- |
| Tool selection | Both the plan and completed tool calls match the expected ordered list, including turns requiring no tools |
| SQL execution | Six sets of returned rows match hand-calculated values and the verifier accepts the evidence |
| Context precision and recall | Count distinct retrieved and relevant document IDs per question, then aggregate intersections and denominators across answerable cases |
| Answer relevance | Every expected passage occurs in the answer |
| Extractive faithfulness | The complete answer matches the cited source text and the independently expected budget comparison |
| Citation integrity | IDs, filenames, pages and passages agree with the fixture |
| Abstention | Two unsupported requests return no citations and a no-evidence response |
| Hybrid and follow-ups | Both sources contribute, the last metric survives small talk, sessions stay isolated and a file reference resolves |
| Unsupported claims | Five deliberately changed claims are flagged and five supported claims are accepted |

Latency uses nearest-rank p50 and p95 for local workflow calls, excluding setup and HTTP transport. Zero tokens and model cost are expected in this profile. They do not estimate hosted inference costs. No hardware-dependent latency cutoff is enforced.

Use `python -m tests.integration.eval_retrieval` separately with the local MiniLM embedder and cross-encoder available to compare hybrid retrieval against BM25. The full pytest suite also checks the independent sales calculations, conversation API, streaming, tool permissions and failures. Pytest and the evaluation gate create temporary sales and system storage before application imports. See [Testing](TESTING.md) for CI and local checks.

## Check a custom answer

Open **Admin Console → Evidence checks**. Enter a question and answer. Add original evidence for claim support and an expected answer for reference coverage. Use short statements, one fact per sentence. Inspect every flagged clause against the source.

The same signed-in check is available at `POST /api/eval/score`. Example input

```json
{
  "question": "West budget?",
  "answer": "West budget is INR 2600.",
  "context": "West budget is INR 2300.",
  "reference": "West budget is INR 2300.",
  "retrieved_ids": ["west", "east"],
  "relevant_ids": ["west"]
}
```

The first clause is flagged. Document precision is 0.5 and recall is 1. The caller provides both ID sets. They are labels for comparison and do not grant document access. Flat source rows can be supplied via `source_data`.

### Interpret the API

- `lexical_v1` uses rules. It cannot determine truth or prove that an answer is free of hallucinations. It can miss changed relationships and can flag valid paraphrases, translated text or derived calculations.
- Faithfulness is the fraction of answer clauses supported by a single supplied evidence clause. Text needs at least 80% term coverage. Numeric claims require full term coverage and matching ordered numbers and scales. Simple negations and opposing trends are checked separately.
- Relevance is the fraction of non-stopword question terms in the answer. Completeness is the fraction of expected clauses supported by the answer. The overall score is the mean of those two values and faithfulness only when all three exist.
- Hallucination detection is a review flag for unsupported clauses. Clause indices start at one. Missing evidence yields null for both support and the flag. Missing labels and zero denominators yield null for affected metrics.
- Scores and history use the same zero-to-one scale. Earlier history entries used a ten-point overall scale. Clients must handle nulls.
- `GET /api/eval/history` returns up to 50 recent checks for the current account. The process-local buffer holds 500 checks in total and resets on restart. It includes a 200-character question preview and diagnostics. It does not store answers, reference text or evidence.

These fixtures are regression checks. Evaluate a representative held-out dataset with human-reviewed labels and live provider measurements before setting production quality targets.
