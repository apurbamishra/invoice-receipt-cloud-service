from fastapi import APIRouter

from app.models.invoice import CalculationRequest, CalculationResponse
from app.services.calculator import calculate_invoice

router = APIRouter()


@router.post("/calculate", tags=["Invoices"])
async def calculate(invoice: CalculationRequest) -> CalculationResponse:
    """Calculate NPR totals without saving an invoice.

    Send prices and percentages as decimal strings for exact input. Discount
    applies before tax. Lines, discount and tax round half up to two places.
    Include the preview object to validate both contacts and the invoice date.
    """
    return calculate_invoice(invoice)
