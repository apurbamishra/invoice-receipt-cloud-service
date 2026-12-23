from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.invoice import Contact
from app.models.record import RecordedPayment
from app.services.invoices import display_reference
from app.storage.errors import InvoiceConflict, InvoiceNotFound


class Payment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    amount: Decimal = Field(gt=0, decimal_places=2)
    payment_date: date
    method: Literal["Cash", "Bank Transfer", "Digital Wallet", "Card", "Other"]
    transaction_reference: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=500)

    @field_validator("amount")
    @classmethod
    def precision(cls, value):
        if value.as_tuple().exponent < -2:
            raise ValueError("Use at most two decimal places")
        return value

    @field_validator("payment_date", mode="before")
    @classmethod
    def calendar(cls, value):
        if not isinstance(value, str) or len(value) != 10 or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Use YYYY-MM-DD")
        return value


class Receipt(RecordedPayment):
    reference: str
    invoice_reference: str
    invoice_id: str
    business: Contact
    customer: Contact
    grand_total: Decimal
    total_paid: Decimal


def receipts(record):
    result = []
    paid = Decimal("0.00")
    for entry in record.payment_history:
        paid += entry.amount
        fields = entry.model_dump()
        if not isinstance(entry, RecordedPayment):
            fields.update(payment_id=entry.request_id, payment_date=entry.paid_at.date(),
                          method="Other", transaction_reference="", notes="", balance=record.grand_total-paid)
        result.append(Receipt(**fields, total_paid=paid, grand_total=record.grand_total,
                              reference=f"REC-{fields['payment_date'].year}-{entry.receipt_id.removeprefix('REC-')[:8].upper()}",
                              invoice_id=record.invoice_id, business=record.business, customer=record.customer,
                              invoice_reference=display_reference(record.invoice_id, record.invoice_date)))
    return result


def receipt(record, rid):
    for item in receipts(record):
        if item.receipt_id == rid:
            return item
    raise InvoiceNotFound()


def replay(record, key, payment):
    for item in receipts(record):
        if item.request_id == key:
            if any(getattr(item, k) != v for k, v in payment.model_dump().items()):
                raise InvoiceConflict()
            return item


def record_payment(store, identifier, payment, key):
    saved = store.get(identifier)
    record = saved.record
    previous = replay(record, key, payment)
    if previous:
        return previous, False
    if payment.amount > record.outstanding_balance:
        raise ValueError("Payment exceeds the outstanding balance.")
    with localcontext() as ctx:
        ctx.prec = 50
        balance = record.outstanding_balance - payment.amount
        fields = payment.model_dump()
        fields["amount"] = payment.amount.quantize(Decimal("0.01"))
        entry = RecordedPayment(**fields, balance=balance, request_id=key, paid_at=datetime.now(UTC),
                                receipt_id="REC-"+uuid4().hex, payment_id="PAY-"+uuid4().hex)
        updated = record.model_copy(update=dict(payment_history=[*record.payment_history, entry],
            outstanding_balance=balance, paid_amount=record.grand_total-balance,
            payment_status="partial" if balance else "paid"))
    try:
        return receipts(store.update(updated, saved.etag).record)[-1], True
    except InvoiceConflict:
        previous = replay(store.get(identifier).record, key, payment)
        if previous:
            return previous, False
        raise
