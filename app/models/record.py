"""Persistent invoice format. Previews never construct a record."""

from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.models.invoice import CalculationRequest, CalculationResponse, Contact, Percentage
from app.services.calculator import calculate_invoice

ID_PATTERN = r"^INV-[0-9a-f]{32}$"
Reference = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class PaymentEntry(BaseModel):
    """Reserved for future payments, with the receipt linked in the same entry."""

    request_id: Reference
    amount: Decimal = Field(gt=0, decimal_places=2)
    paid_at: AwareDatetime
    receipt_id: Reference

    @field_serializer("amount", when_used="json")
    def amount_text(self, value: Decimal) -> str:
        return format(value, ".2f")


class RecordedPayment(PaymentEntry):
    payment_id: Reference
    payment_date: date
    method: Literal["Cash", "Bank Transfer", "Digital Wallet", "Card", "Other"]
    transaction_reference: str = Field(max_length=100)
    notes: str = Field(max_length=500)
    balance: Decimal = Field(ge=0, decimal_places=2)


class InvoiceRecord(CalculationResponse):
    model_config = ConfigDict(extra="forbid", json_schema_extra={})

    invoice_id: str = Field(pattern=ID_PATTERN)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    invoice_date: date
    business: Contact
    customer: Contact
    notes: str = Field(max_length=2000)
    currency: Literal["NPR"]
    discount_percentage: Percentage
    tax_percentage: Percentage
    paid_amount: Decimal = Field(ge=0, decimal_places=2)
    outstanding_balance: Decimal = Field(ge=0, decimal_places=2)
    payment_status: Literal["unpaid", "partial", "paid"]
    payment_history: list[RecordedPayment | PaymentEntry]

    @field_serializer("paid_amount", "outstanding_balance", "subtotal", "discount_amount",
                      "taxable_amount", "tax_amount", "grand_total", when_used="json")
    def amount_text(self, value: Decimal) -> str:
        return format(value, ".2f")

    @field_serializer("discount_percentage", "tax_percentage", when_used="json")
    def rate_text(self, value: Decimal) -> str:
        return format(value, "f")

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if self.updated_at < self.created_at:
            raise ValueError("Update predates creation")
        expected = calculate_invoice(CalculationRequest(
            items=self.items,
            discount_percentage=self.discount_percentage,
            tax_percentage=self.tax_percentage,
        ))
        if any(getattr(self, key) != getattr(expected, key) for key in CalculationResponse.model_fields):
            raise ValueError("Invoice amounts do not match the items")

        # Canonicalise item precision using the validated calculation.
        self.items = expected.items
        for field in ("request_id", "receipt_id"):
            if len({getattr(p, field) for p in self.payment_history}) != len(self.payment_history):
                raise ValueError("Duplicate payment or receipt reference")
        with localcontext() as context:
            context.prec = 50
            remaining = self.grand_total
            for entry in self.payment_history:
                remaining -= entry.amount
                if isinstance(entry, RecordedPayment) and entry.balance != remaining:
                    raise ValueError("Incorrect historical balance")
            paid = sum((p.amount for p in self.payment_history), Decimal("0.00"))
            if paid != self.paid_amount or self.outstanding_balance != self.grand_total - paid:
                raise ValueError("Inconsistent payment balance")
        status = "unpaid" if not paid else "paid" if paid == self.grand_total else "partial"
        if self.payment_status != status:
            raise ValueError("Inconsistent payment status")
        return self


def new_invoice(request: CalculationRequest, *, identifier: UUID | None = None) -> InvoiceRecord:
    """Build a new record only when a caller explicitly requests creation."""
    if request.preview is None:
        raise ValueError("Invoice details are required")
    totals = calculate_invoice(request)
    now = datetime.now(UTC)
    return InvoiceRecord(
        **request.preview.model_dump(),
        **totals.model_dump(),
        invoice_id=f"INV-{(identifier or uuid4()).hex}",
        created_at=now,
        updated_at=now,
        paid_amount=Decimal("0.00"),
        outstanding_balance=totals.grand_total,
        payment_status="unpaid",
        payment_history=[],
    )
