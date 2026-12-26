# Document search and routing

## Try it locally

1. Start the [backend](BACKEND_HEALTH.md), sign in and open Document Vault.
2. Upload two text PDFs with different values for the same metric. Choose **Ask** on each file and enter the same question. Check the filename, page and excerpt.
3. In Ask AI, request the metric from both PDFs. Include a filename to narrow the search. Mention database actuals and the PDF together to request both sources.
4. Ask about a missing term. The document endpoint should return no citations when no passage matches. A match is a quoted passage, not a guarantee that it answers the question.

## How it works

Explicit document references take precedence over metric keywords. Causal metric questions request both SQL and document evidence. Forecasts use the analytics route. For unclear requests with searchable files the planner tries document search. Without files, it can ask the configured classifier or return a scope redirect.

## Retrieval and evidence

The authenticated search path uses SQLite FTS5 BM25. A local embedding model adds a second search over stored passage vectors. Both searches filter by owner and document ID. The global Chroma collection is excluded because a filename alone cannot establish ownership.

- Page-based passages prefer paragraph and sentence boundaries, with up to 900 characters and roughly 120 characters of overlap.
- Per document, retrieve up to 12 lexical and 12 cosine matches. The initial cosine threshold is 0.45. Reciprocal rank fusion combines them with a constant of 60.
- When available, the MS MARCO MiniLM cross-encoder rescores up to 32 candidates. If a model fails, the search retains available evidence. Vectors are scanned locally, so measure latency before using large collections.
- Check every citation against its owner, document ID, filename, stored passage ID, page and verbatim text. Show up to five excerpts, prioritizing different sources. A verified excerpt can still be irrelevant or contain an OCR error. Non-PDF formats use page 1.
- Comparison questions flag missing sources. A numeric difference is shown only for two simple budget passages with matching explicit currencies and no OCR. Example inputs are `Budget INR 5400` and `Budget INR 8700`. Other comparisons show evidence excerpts for review.

## Scanned files

On image pages without an existing text layer the server uses local Tesseract with English language data. The API Dockerfiles install the engine and English pack. For local installs make sure `tesseract --list-langs` includes `eng`. The preview identifies OCR pages. Always verify names and numbers against the original. Pages with existing text and embedded scans may need manual review.

Limit each PDF to 500 pages and 30 OCR pages. OCR uses a 12-second per-page timeout and a 60-second processing budget. Unlock encrypted files before uploading. A failed scan raises a validation error.

## Storage and upgrade

- Require SQLite with FTS5. Retain the system database and original files under persistent storage. Back up both before upgrading.
- Existing SQLite document records without scoped passages appear unindexed. Use **Reindex** in the vault or `POST /api/documents/{doc_id}/reindex` with the original file available. JSON-only legacy records need separate migration.
- Files are limited to 10 MiB and 5,000 passages. Blank and unreadable documents are rejected. Enable local models and choose **Reindex file** in the preview to add vectors to existing text-only indexes. The original file must still be available.
- `POST /api/documents/search` searches the user's files. `POST /api/documents/{doc_id}/ask` restricts retrieval to one owned file. Both accept a JSON object with a question field.
- Monitoring reports scoped chunk counts. The health endpoint's rag flag still describes the optional vector stack. Offline full-text search can work even with degraded vector health.
- Deletion removes the active scoped index and original file. Old vector collections, reports, chat history and backups require their own retention policy.

## Verification

Run the [test commands](BACKEND_HEALTH.md) on a disposable checkout. The suite resets sample data. See [document regression tests](../tests/integration/test_document_scope.py) for routing, two-PDF retrieval, account separation, invalid uploads and deletion.

The original three-question routing gate uses a fake document pipeline. For retrieval tests use [the evidence suite](../tests/integration/test_evidence.py) and [the local model evaluation](../tests/integration/eval_retrieval.py).

```sh
python -m pytest tests/integration/test_evidence.py -q
python -m tests.integration.eval_retrieval
```

The second command requires the RAG dependency profile, all-MiniLM-L6-v2 and cross-encoder/ms-marco-MiniLM-L-6-v2. It uses six synthetic passages and a temporary database.

| Method | Correct first source | Correct abstentions | Exact citations |
| --- | ---: | ---: | ---: |
| BM25 | 5/8 | 4/4 | 5/5 |
| Hybrid with cross-encoder | 8/8 | 4/4 | 8/8 |

These local results measure a small authored sample. They do not establish production recall, real-world OCR accuracy or generated answer quality.
