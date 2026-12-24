# Document search and routing

## Try it locally

1. Start the [backend](BACKEND_HEALTH.md), sign in and open Document Vault.
2. Upload two text PDFs with different values for the same metric. Choose **Ask** on each file and enter the same question. Check the filename, page and excerpt.
3. In Ask AI, request the metric from both PDFs. Include a filename to narrow the search. Mention database actuals and the PDF together to request both sources.
4. Ask about a missing term. The document endpoint should return no citations when no passage matches. A match is a quoted passage, not a guarantee that it answers the question.

## How it works

Explicit document references take precedence over metric keywords. Causal metric questions request both SQL and document evidence. Forecasts use the analytics route. For unclear requests with searchable files the planner tries document search. Without files, it can ask the configured classifier or return a scope redirect.

Authenticated document requests search SQLite FTS5 passages filtered by owner and optional document ID. A loaded local embedding model can break lexical score ties among up to 16 candidates. Model failure leaves keyword ranking intact. The legacy global Chroma collection is excluded from these requests because a matching filename does not establish ownership.

Answers return up to five source excerpts. A page number identifies a PDF page. Other formats use page 1. Cross-file requests can return several sources. The current search does not perform automatic arithmetic, OCR or free-form synthesis across files. A matching keyword may be insufficient evidence for a causal explanation.

## Storage and upgrade

- Require SQLite with FTS5. Retain the system database and original files under persistent storage. Back up both before upgrading.
- Existing SQLite document records without scoped passages appear unindexed. Use **Reindex** in the vault or `POST /api/documents/{doc_id}/reindex` with the original file available. JSON-only legacy records need separate migration.
- Files are limited to 10 MiB and 5,000 passages. Blank, unreadable or image-only PDFs are rejected. Empty pages in mixed PDFs have no searchable text.
- `POST /api/documents/search` searches the user's files. `POST /api/documents/{doc_id}/ask` restricts retrieval to one owned file. Both accept a JSON object with a question field.
- Monitoring reports scoped chunk counts. The health endpoint's rag flag still describes the optional vector stack. Offline full-text search can work even with degraded vector health.
- Deletion removes the active scoped index and original file. Old vector collections, reports, chat history and backups require their own retention policy.

## Verification

Run the [test commands](BACKEND_HEALTH.md) on a disposable checkout. The suite resets sample data. See [document regression tests](../tests/integration/test_document_scope.py) for routing, two-PDF retrieval, account separation, invalid uploads and deletion.

The small three-question routing gate uses a fake document pipeline. Its score measures those examples only. The HTTP tests use real synthetic files and a temporary database. The optional model tie-breaker test uses synthetic vectors. Production capacity, hosted model quality and access control outside these document workflows require separate validation.
