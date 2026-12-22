from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parents[1] / "templates")


@router.get("/")
async def dashboard(request: Request):
    # The empty collection is the starting state until invoice storage is available.
    return templates.TemplateResponse(request, "dashboard.html", {"invoices": []})


@router.get("/create-invoice")
async def create_invoice(request: Request):
    return templates.TemplateResponse(request, "create_invoice.html")


@router.get("/invoice-history")
async def invoice_history(request: Request):
    return templates.TemplateResponse(request, "invoice_history.html")
