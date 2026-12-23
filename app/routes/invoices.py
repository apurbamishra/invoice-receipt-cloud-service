"""Synchronous routes run blocking storage calls in FastAPI's worker pool."""

from datetime import date
from functools import cache
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response
from pydantic import UUID4

from app.models.record import ID_PATTERN, InvoiceRecord
from app.services.invoices import History, InvoiceRequest, InvoiceResponse, Status, history, save_invoice
from app.services.payments import Payment, Receipt, receipt, receipts, record_payment
from app.services.pdf import render
from app.storage.pdf import cached_pdf
from app.services.invoices import display_reference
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


ReceiptId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


@router.post("/{invoice_id}/payments", status_code=201, responses={200: {"model": Receipt}, 409: {"description": "Payment conflict"}})
def pay(invoice_id: InvoiceId, payment: Payment, store: Store, response: Response,
        idempotency_key: Annotated[UUID4, Header()]) -> Receipt:
    """Record a payment already received. Reuse the same key and body for retries."""
    try:
        result, created = record_payment(store, invoice_id, payment, str(idempotency_key))
    except ValueError as error:
        raise HTTPException(422, "Check the payment amount and outstanding balance.") from error
    response.status_code = 201 if created else 200
    return result


@router.get("/{invoice_id}/payments")
def payment_history(invoice_id: InvoiceId, store: Store) -> list[Receipt]:
    return receipts(store.get(invoice_id).record)


@router.get("/{invoice_id}/receipts/{receipt_id}")
def read_receipt(invoice_id: InvoiceId, receipt_id: ReceiptId, store: Store) -> Receipt:
    return receipt(store.get(invoice_id).record, receipt_id)


def document(store, invoice_id, rid=None):
    saved = store.get(invoice_id)
    record = saved.record
    item = receipt(record, rid) if rid else None
    key = f"receipt-pdfs/{rid}.pdf" if rid else f"invoice-pdfs/{invoice_id}.pdf"
    name = item.reference if item else display_reference(invoice_id, record.invoice_date)
    source = item.model_dump_json() if item else saved.etag
    data = cached_pdf(store, key, invoice_id, source, lambda: render(record, item))
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{name}.pdf"', "Cache-Control": "private, no-store"})


@router.get("/{invoice_id}/pdf", response_class=Response)
def invoice_pdf(invoice_id: InvoiceId, store: Store):
    return document(store, invoice_id)


@router.get("/{invoice_id}/receipts/{receipt_id}/pdf", response_class=Response)
def receipt_pdf(invoice_id: InvoiceId, receipt_id: ReceiptId, store: Store):
    return document(store, invoice_id, receipt_id)
