"""Synchronous routes run blocking storage calls in FastAPI's worker pool."""

from datetime import date
from functools import cache
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response
from pydantic import UUID4

from app.models.record import ID_PATTERN, InvoiceRecord
from app.services.invoices import History, InvoiceRequest, InvoiceResponse, Status, history, save_invoice
from app.storage.s3 import S3InvoiceStore

router = APIRouter(prefix="/api/invoices", tags=["Invoices"],
                   responses={503: {"description": "Invoice storage unavailable"}})


@cache
def get_store() -> S3InvoiceStore:
    return S3InvoiceStore.from_env()


Store = Annotated[S3InvoiceStore, Depends(get_store)]
InvoiceId = Annotated[str, Path(pattern=ID_PATTERN)]


@router.post("", status_code=201, response_model=InvoiceResponse, responses={
    200: {"model": InvoiceResponse, "description": "Recovered a previous save"},
    409: {"description": "Conflicting submission"},
})
def create_invoice(draft: InvoiceRequest, response: Response, store: Store,
                   idempotency_key: Annotated[UUID4, Header(
                       description="New random UUID4 per draft. Reuse for retries.",
                       examples=["62633c85-61ae-42a8-8e8a-8e61af98dd41"])]) -> InvoiceRecord:
    """Validate, recalculate and permanently save an invoice in private storage."""
    record, created = save_invoice(store, draft, idempotency_key)
    response.status_code = 201 if created else 200
    response.headers["Location"] = f"/api/invoices/{record.invoice_id}"
    return record


@router.get("")
def list_invoices(store: Store, q: str = "", status: Status | None = None,
                  start: date | None = None, end: date | None = None,
                  page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100)) -> History:
    """Search display references, full IDs or customer names, newest saves first.

    Filter by payment status and inclusive invoice dates. Totals cover all matches.
    """
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date.")
    return history(store, q, status, start, end, page, page_size)


@router.get("/{invoice_id}", response_model=InvoiceResponse, responses={404: {"description": "Invoice not found"}})
def read_invoice(invoice_id: InvoiceId, store: Store) -> InvoiceRecord:
    """Retrieve the complete validated invoice by its permanent number."""
    return store.get(invoice_id).record
