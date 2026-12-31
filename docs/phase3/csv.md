# Staging CSV uploads

Only the standalone staging app mounts the write routes. The sample importer stays local. Staging requires an active, non-anonymous Supabase membership. Use synthetic records.

## File contract

Send UTF-8 CSV, optionally with a BOM, with exactly two columns in the order shown.

```csv
region,amount
West,125.25
East,-12.00
```

The HTTP endpoint limits the file to 2 MiB and 1–10,000 data rows. Use a simple ASCII .csv name up to 100 characters. Regions must be printable, 1–100 characters, and cannot start with =, +, - or @. Signed decimal amounts allow a leading minus, 16 integer digits and up to two fractional digits. The original file bytes are discarded after parsing. Each import stores rows under a revision and retains the dataset's initial name. The per-user limit is 20 versions per workspace across datasets.

## Staging setup and checks

Run the disposable PostgreSQL workflow before deployment. Apply only write_schema.sql in a single transaction after the original read schema. Never install the disposable fixture or checks on a hosted database. Expose only workspace_api. The authenticated role can call the write RPC directly, so the database independently checks the authenticated identity, active membership, ownership, revision, normalized values and quota. Keep the privileged helper in workspace_private. No direct table write permissions are granted.

POST a text/csv body to /api/private/workspaces/{workspace}/csv with X-Filename. Add X-Dataset and X-Revision for a new revision of an existing dataset. The revision must be the latest. Concurrent stale changes return 409. Refresh before retrying an interrupted write. A new dataset request can create a duplicate if sent twice.

DELETE /api/private/workspaces/{workspace}/datasets/{dataset}/revisions/{latest} removes the entire dataset, all versions and sales rows in a transaction. The last segment is a concurrency check. The UI asks for confirmation. No in-app undo or backup erasure guarantee is provided.

Before rollout, verify two live accounts, exact totals before and after appending, cross-owner denial, cancellation, deletion, and revocation. Confirm no unexpected grants or exposed schemas. To withdraw writes, roll back the staging app and revoke EXECUTE on both change_dataset functions from authenticated in the same maintenance window.
