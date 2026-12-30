# Lumina workspace · Phase 2

Next.js and TypeScript client for the private workspace design. The current release runs calculations in one browser tab. Importing a file never sends it to an analysis service. Only the theme preference persists. Reload or use **Clear data and restore sample** to discard local data.

## Try it

Use Node 22.18 or newer. From the web directory run `npm ci` and `npm run dev`. For a static build use `npm run build` and serve the out directory. For the self-contained browser version run `npm run offline` and open Lumina.html. The offline build blocks network connections and contains no customer data.

Choose **Import your CSV**, inspect the preview and confirm the grouping and amount columns. Try this UTF-8 file.

```csv
Region,Sales
West,100
West,50
East,200
```

West should total 150 and East 200. Inspect a group, export the filtered totals or ask for the average per row. Filtering affects the chart and export only. The overview figures and calculator use the entire file.

## Limits

- CSV only. Up to 2 MiB, 10,000 rows and 50 columns. Use one unit and plain numbers with up to two decimal places. Group labels are trimmed. Blank group labels and invalid amounts are rejected.
- The local question panel supports exact labels, total, highest and average. No remote model, login, document retrieval, private storage or background agent is connected in this phase.
- `npm test` checks the calculations. After building the offline file, `node checks/browser.mjs` runs Chrome with Playwright. The workflow also compiles the Next.js export.

The public sample and authenticated FastAPI frontend retain their separate entry points. See the [workspace requirements](../docs/phase1/README.md).
