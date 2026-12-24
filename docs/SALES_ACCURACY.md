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
