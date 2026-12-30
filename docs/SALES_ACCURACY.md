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

## Hinglish sales questions

The SQLite sales path recognizes a limited set of Roman-script Hindi phrases mixed with English business terms. It returns English explanations. These rules also work through the sales tool.

| Example | Interpretation |
| --- | --- |
| Pichle 3 mahine ki sales dikhao | Total revenue for the three completed calendar months before this month. The supported count is 1 to 120. |
| Kis region mein sabse zyada revenue aaya? | Highest revenue region across recorded dates. Use sabse kam for the lowest. |
| Har category ke top 3 products batao | Up to three products ranked separately in each category. Revenue is the default measure. The full results table may contain more than ten rows. |
| Iss month aur last month ki sales compare karo | Previous calendar month and current month through today. The difference uses the displayed totals. This is a partial current month. |
| Revenue aur quantity dono region-wise dikhao | Revenue and summed sales quantity by region, ordered by revenue. Both measures appear in text and table. The default chart shows revenue. |

Use dono or both to explicitly request the supported revenue and quantity pair. Asking for multiple measures without that marker may prompt clarification. The pair does not support rankings or averages. Missing months are not filled with zeros. Ask for an explicit date range when a rolling interval is needed. Unrecognized phrasing can still require review of the displayed scope.

## Regional exclusions and comparisons

| Question | Expected scope |
|---|---|
| Show revenue by region leaving out East | One row per remaining region with data |
| Show sales for all regions but West | One combined total excluding West |
| East ko hata kar baaki regions ki sales dikhao | Separate totals for the other regions |
| North ke bina total sales batao | One combined total excluding North |
| Show revenue for South and Central side by side | Two regional totals when both have data |

The exclusion examples above each omit one region. For a reliable fallback, use “Show revenue by region without East”. An ambiguous list or an unsupported exclusion marker should trigger clarification. The verifier derives the exclusion from word order separately from the SQL compiler, checks the query predicate and inspects regional labels when present. For combined totals there is no region column to inspect. The verifier does not independently recompute every aggregate.

Run `python -m pytest tests/integration/test_exclusion_scope.py` to check against the source records, including substituted plans, unexpected rows and a mixed document lookup.

### Phase 3 — two named exclusions

The following complete requests also accept two distinct regions joined by “and” or “aur”.

| Request | Result |
|---|---|
| Show revenue without East and West | Combined revenue from the other regions |
| Show sales by region leaving out South and Central | Separate totals for the other regions with sales |
| North aur West ke bina total sales batao | Combined revenue excluding both regions |
| West aur East ko hata kar baaki regions ki sales dikhao | Separate totals for the remaining regions with sales |

The pair must use known region names. Repeated names, “or”, longer lists and additional filters on a pair require clarification. For the supported pair forms, the SQL uses two inequalities joined by AND. The verifier checks both operands against the request, the full predicate, the displayed scope and any returned regional labels. Combined totals are checked against source records in integration tests. Runtime verification does not recompute the aggregate.
