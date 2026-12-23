"""Conditional invoice creation and history queries over S3 summaries."""

from collections import Counter
from datetime import date, datetime
from decimal import Decimal, localcontext
from functools import lru_cache
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.invoice import CalculationRequest, PreviewDetails
from app.models.record import InvoiceRecord, new_invoice
from app.storage.errors import DuplicateInvoice, InvoiceConflict
from app.storage.s3 import S3InvoiceStore


def display_reference(invoice_id: str, invoice_date: date) -> str:
    """Human-readable label only. Always address records by their full ID."""
    prefix = invoice_id.removeprefix("INV-")[:8].upper()
    return f"INV-{invoice_date.year:04d}-{prefix}"


class InvoiceResponse(InvoiceRecord):
    """Keep presentation fields out of the canonical S3 document."""

    @computed_field
    @property
    def reference(self) -> str:
        return display_reference(self.invoice_id, self.invoice_date)


class InvoiceRequest(CalculationRequest):
    preview: PreviewDetails
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "items": [{"description": "Notebook", "quantity": 3, "unit_price": "10.10"}],
        "discount_percentage": "5", "tax_percentage": "13",
        "preview": {"business": {"name": "Example Shop"}, "customer": {"name": "Example Studio"},
                    "invoice_date": "2026-04-15", "notes": "Fictional example"},
    }]})


def save_invoice(store: S3InvoiceStore, draft: InvoiceRequest, key: UUID) -> tuple[InvoiceRecord, bool]:
    # Derive one object key per submission, even across workers and restarts.
    identifier = uuid5(NAMESPACE_URL, f"invoicecloud:invoice:{key}")
    record = new_invoice(draft, identifier=identifier)
    try:
        return store.create(record).record, True
    except DuplicateInvoice:
        original = store.get(record.invoice_id).record
        fields = ("business", "customer", "invoice_date", "notes", "items",
                  "discount_percentage", "tax_percentage")
        if any(getattr(original, field) != getattr(record, field) for field in fields):
            raise InvoiceConflict("Submission key already used.") from None
        return original, False


Status = Literal["unpaid", "partial", "paid"]


class Summary(BaseModel):
    reference: str
    ambiguous: bool = False
    invoice_id: str
    created_at: datetime
    invoice_date: date
    customer_name: str
    grand_total: Decimal
    paid_amount: Decimal
    outstanding_balance: Decimal
    payment_status: Status
    synthetic: bool


class History(BaseModel):
    items: list[Summary]
    total: int
    page: int
    page_size: int
    invoiced: Decimal
    paid: Decimal
    outstanding: Decimal


@lru_cache(maxsize=1024)
def summary(store: S3InvoiceStore, invoice_id: str, etag: str) -> Summary:
    """The listing ETag invalidates individual cached rows after updates."""
    record = store.get(invoice_id).record
    return Summary(
        reference=display_reference(invoice_id, record.invoice_date),
        invoice_id=invoice_id, created_at=record.created_at, invoice_date=record.invoice_date,
        customer_name=record.customer.name, grand_total=record.grand_total,
        paid_amount=record.paid_amount, outstanding_balance=record.outstanding_balance,
        payment_status=record.payment_status, synthetic=record.notes.startswith("SYNTHETIC TEST DATA"),
    )


def history(store: S3InvoiceStore, q: str, status: Status | None, start: date | None,
            end: date | None, page: int, page_size: int) -> History:
    term = q.strip().casefold()
    # Count across the complete listing, including records hidden by filters.
    counts = Counter()
    matches = []
    for invoice_id, etag in store.list_invoice_versions():
        row = summary(store, invoice_id, etag)
        counts[row.reference] += 1
        if term and not any(term in value.casefold() for value in
                            (row.reference, invoice_id, row.customer_name)):
            continue
        if status and row.payment_status != status:
            continue
        if (start and row.invoice_date < start) or (end and row.invoice_date > end):
            continue
        matches.append(row)
    matches.sort(key=lambda row: (row.created_at, row.invoice_id), reverse=True)
    offset = (page - 1) * page_size
    # Never mutate a cached summary when marking collisions.
    items = [row.model_copy(update={"ambiguous": counts[row.reference] > 1})
             for row in matches[offset:offset + page_size]]
    with localcontext() as context:
        context.prec = 50
        return History(
            items=items, total=len(matches), page=page, page_size=page_size,
            invoiced=sum((row.grand_total for row in matches), Decimal("0.00")),
            paid=sum((row.paid_amount for row in matches), Decimal("0.00")),
            outstanding=sum((row.outstanding_balance for row in matches), Decimal("0.00")),
        )
