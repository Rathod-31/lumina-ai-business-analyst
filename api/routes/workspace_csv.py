"""Bounded UTF-8 CSV ingestion for the private sales schema."""
import csv
import io
import re
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Path, Request
from starlette.concurrency import run_in_threadpool

LIMIT = 2 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,95}\.[Cc][Ss][Vv]")
AMOUNT = re.compile(r"-?[0-9]{1,16}(?:\.[0-9]{1,2})?")


def parse_sales(raw: bytes):
    if len(raw) > LIMIT:
        raise HTTPException(413, "File exceeds 2 MiB")
    rows = []
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if [s.strip().lower() for s in next(reader, [])] != ["region", "amount"]:
            raise ValueError
        for row in reader:
            if len(rows) >= 10000:
                raise HTTPException(413, "Too many rows")
            if len(row) != 2:
                raise ValueError
            region, amount = (s.strip(" ") for s in row)
            if (not 1 <= len(region) <= 100 or region != region.strip()
                    or not region.isprintable() or region[0] in "=+-@"
                    or not AMOUNT.fullmatch(amount)):
                raise ValueError
            rows.append([region, amount])
        if not rows:
            raise ValueError
    except (csv.Error, ValueError):
        raise HTTPException(422, "Invalid region,amount CSV") from None
    return rows


def add_csv_routes(router, authenticated, row_type):
    def mutate(gateway, workspace, dataset, expected, name, rows, operation):
        payload = dict(p_workspace_id=str(workspace), p_dataset_id=str(dataset) if dataset else None,
                       p_expected=expected, p_filename=name, p_rows=rows, p_operation=operation)
        result = gateway.rpc("change_dataset", payload, row_type, 1)
        if not result:
            raise HTTPException(409, "Unavailable dataset, revision or capacity")
        record = result[0]
        if (record.workspace_id != workspace or (dataset and record.dataset_id != dataset)
                or record.revision != expected + int(operation == "save")
                or (not dataset and record.filename != name)):
            raise HTTPException(503, "Unverified change receipt")
        return record

    @router.post("/{workspace_id}/csv", response_model=row_type)
    async def upload(workspace_id: UUID, request: Request, gateway=Depends(authenticated),
                     x_filename: str = Header(), x_dataset: UUID | None = Header(None),
                     x_revision: int = Header(0, ge=0, le=2147483646)):
        if (not NAME.fullmatch(x_filename) or (x_dataset is None) != (x_revision == 0)
                or request.headers.get("content-type", "").split(";")[0].strip().lower() != "text/csv"
                or "content-encoding" in request.headers):
            raise HTTPException(422, "Invalid CSV upload")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > LIMIT:
                raise HTTPException(413, "File exceeds 2 MiB")
            raw.extend(chunk)
        rows = await run_in_threadpool(parse_sales, raw)
        return await run_in_threadpool(mutate, gateway, workspace_id, x_dataset, x_revision,
                                       x_filename, rows, "save")

    @router.delete("/{workspace_id}/datasets/{dataset_id}/revisions/{expected}", response_model=row_type)
    def delete_dataset(workspace_id: UUID, dataset_id: UUID, expected: int = Path(ge=1, le=2147483647),
                       gateway=Depends(authenticated)):
        return mutate(gateway, workspace_id, dataset_id, expected, None, None, "delete")
