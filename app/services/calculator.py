"""Invoice calculations use only validated item inputs and percentages."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.models.invoice import CalculatedItem, CalculationRequest, CalculationResponse


def money(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_invoice(invoice: CalculationRequest) -> CalculationResponse:
    # Keep intermediate products exact, even for large subtotals and fractional rates.
    with localcontext() as context:
        context.prec = 50
        items = [
            CalculatedItem(
                description=item.description,
                quantity=item.quantity,
                unit_price=money(item.unit_price),
                line_amount=money(item.quantity * item.unit_price),
            )
            for item in invoice.items
        ]
        subtotal = sum((item.line_amount for item in items), Decimal("0.00"))
        # Round the discount before deriving the tax base, then round the tax.
        discount = money(subtotal * invoice.discount_percentage / 100)
        taxable = subtotal - discount
        tax = money(taxable * invoice.tax_percentage / 100)

        return CalculationResponse(
            items=items,
            subtotal=subtotal,
            discount_percentage=invoice.discount_percentage,
            discount_amount=discount,
            taxable_amount=taxable,
            tax_percentage=invoice.tax_percentage,
            tax_amount=tax,
            grand_total=taxable + tax,
        )
