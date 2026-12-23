"""Validated inputs for live totals and unsaved invoice previews."""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator


def plain_decimal(value: object) -> object:
    # Decimal also accepts underscores and exponents, which the form does not.
    if isinstance(value, str) and not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value):
        raise ValueError("Use a decimal number without separators.")
    return value


Percentage = Annotated[
    Decimal,
    Field(ge=0, le=100, decimal_places=12, allow_inf_nan=False),
    BeforeValidator(plain_decimal),
]
Price = Annotated[
    Decimal,
    Field(gt=0, lt=10**12, decimal_places=2, allow_inf_nan=False),
    BeforeValidator(plain_decimal),
]


class Contact(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=150)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=32)
    address: str = Field(default="", max_length=500)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        local = r"[a-zA-Z0-9!#$%&'*+/=?^_`{|}~-]+"
        label = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
        if value and not re.fullmatch(rf"{local}(?:\.{local})*@{label}(?:\.{label})+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if value:
            digits = re.sub(r"[^0-9]", "", value)
            valid_format = re.fullmatch(r"\+?(?:[0-9]|\([0-9]+\))(?:[ -]?(?:[0-9]|\([0-9]+\)))*", value)
            if not valid_format or not 7 <= len(digits) <= 15:
                raise ValueError("Enter a phone number with 7 to 15 digits.")
        return value


class PreviewDetails(BaseModel):
    business: Contact
    customer: Contact
    invoice_date: date
    notes: str = Field(default="", max_length=2000)

    @field_validator("invoice_date", mode="before")
    @classmethod
    def require_calendar_date(cls, value: object) -> str:
        # Do not interpret numeric timestamps as local invoice dates.
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Use a date in YYYY-MM-DD format.")
        return value


class InvoiceItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    description: str = Field(min_length=1, max_length=300)
    quantity: int = Field(strict=True, gt=0, le=999_999_999)
    unit_price: Price = Field(description="Positive NPR price with at most two decimal places.")

    @field_validator("unit_price")
    @classmethod
    def limit_price_precision(cls, value: Decimal) -> Decimal:
        if value.as_tuple().exponent < -2:
            raise ValueError("Use at most two decimal places for a unit price.")
        return value


class CalculationRequest(BaseModel):
    items: list[InvoiceItem] = Field(min_length=1, max_length=200)
    discount_percentage: Percentage = Decimal("0")
    tax_percentage: Percentage = Decimal("0")
    preview: PreviewDetails | None = Field(
        default=None,
        description="Include contact details and the date for draft preview validation. Omit for live totals.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{
                "items": [
                    {"description": "Keyboard", "quantity": 2, "unit_price": "1500.00"},
                    {"description": "Mouse", "quantity": 3, "unit_price": "800.00"},
                    {"description": "Headphones", "quantity": 1, "unit_price": "2500.00"},
                ],
                "discount_percentage": "5",
                "tax_percentage": "13",
            }]
        }
    )


class CalculatedItem(InvoiceItem):
    line_amount: Decimal


class CalculationResponse(BaseModel):
    """Monetary values are decimal strings with exactly two decimal places."""

    currency: Literal["NPR"] = "NPR"
    items: list[CalculatedItem]
    subtotal: Decimal
    discount_percentage: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    tax_percentage: Decimal
    tax_amount: Decimal
    grand_total: Decimal

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{
                "currency": "NPR",
                "items": [
                    {"description": "Keyboard", "quantity": 2, "unit_price": "1500.00", "line_amount": "3000.00"},
                    {"description": "Mouse", "quantity": 3, "unit_price": "800.00", "line_amount": "2400.00"},
                    {"description": "Headphones", "quantity": 1, "unit_price": "2500.00", "line_amount": "2500.00"},
                ],
                "subtotal": "7900.00",
                "discount_percentage": "5",
                "discount_amount": "395.00",
                "taxable_amount": "7505.00",
                "tax_percentage": "13",
                "tax_amount": "975.65",
                "grand_total": "8480.65",
            }]
        }
    )
