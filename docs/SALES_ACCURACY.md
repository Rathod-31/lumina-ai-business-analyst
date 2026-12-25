# Sales answers and verification

Phase 1.5 covers the SQLite sales schema used by the analysis API. The planner selects the source. The SQL agent uses predefined expressions, dimensions and typed dates for SQLite business questions. This limits open-ended SQL generation. Explicit SQL still passes through the existing validator. Other dialects do not use this compiler.

## Metric conventions

| Question | Calculation |
| --- | --- |
| Total sales or revenue | Sum recorded sales revenue including source adjustments |
| Units sold | Sum quantity |
| Order count | Count sales rows. There is no separate order identifier |
| Average deal size or average revenue | Average recorded revenue per sales row |
| Customer count | Count distinct purchasing customers in the selected scope |
| Product count | Count distinct products sold in the selected scope |

Sales region comes from the sale. Product category, customer segment and company name come from dimension tables. The schema does not specify currency.

## Dates and groups

- Last month means the previous full calendar month. Last 30 days includes today and the preceding 29 days. Relative dates use the backend's local date.
- A date range includes both endpoints. A month or quarter without a year includes all available years. Check the period in the response.
- Top and bottom rankings sort by metric and then dimension keys. Ties do not expand the limit.
- The text preview shows up to ten groups. Use the API results for additional rows. The configured row cap still applies.

## Boundaries

This rule-based subset cannot reliably handle arbitrary entities, mixed measures, fiscal calendars or complex comparisons. Some unsupported requests trigger clarification. Inspect the displayed scope and SQL for unfamiliar questions. Numeric and column checks cannot prove intent. A total cannot establish causality.

Chat no longer emits simulated forecasts, model accuracies or anomaly dates. Forecasting endpoints remain separate. HTTP success does not measure predictive quality.

## Reproduction

Use a disposable checkout because tests reset the sample database.

```sh
python -m pytest tests/integration/test_sales_accuracy.py -q
python -m pytest tests/unit tests/integration tests/agent_tests -q
python -m tests.integration.run_eval_gate
```

The new tests read source tables separately and group records in Python. They compare 16 API answers plus a separate region and year case with those calculations. Additional checks cover calendar boundaries, unsupported filters, malformed result rows, missing data and forecast disclosures. Synthetic data does not measure performance on unseen production questions.

## What evidence_checked means for SQLite sales

After a successful sales read, the SQL agent records a temporary checksum of the resolved sales question, sanitized SQL, metric metadata, returned rows and configured cap. The verifier checks for changes, parses the actual SQL with SQLGlot and applies separate interpretation rules in graph/sales_evidence.py. It does not call compile_sales or issue another database query. The temporary checksum is removed before the final state is returned. It detects accidental changes within the process. It does not authenticate the database or its contents.

Checks cover the supported aggregate expressions, projections, dimension joins, grouping, recognized calendar boundaries, segment and region filters, ordering, rank limits, second-place offsets and per-region product rankings. For combined answers, document citations are checked separately. A referenced upload such as West.txt must not silently select the West sales region.

- **evidence_checked** means the supported checks agreed with the read. The answer text can be rebuilt from those rows when it disagrees.
- **failed** suppresses unverified results and skips visualization, report and recommendation steps. Ask a narrower question and check the source if the issue persists.
- **partial** can still provide an available source if another source is unavailable. **query_only** is reserved for reads without a compiled sales interpretation.

This check can miss an unrecognized business constraint. It also conservatively rejects some unsupported requests and alternate SQL shapes. It does not validate upstream fact quality or recompute totals from the source. When updating the sales compiler or SQLGlot, run the independent verification tests and the sales accuracy and scope suites on disposable sample data. Keep the verifier independent of compiler helpers.
