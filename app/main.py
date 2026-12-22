"""InvoiceCloud ASGI application."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routes import health, pages

app = FastAPI(
    title="InvoiceCloud",
    description="Invoice and Receipt Generation Cloud Service",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(pages.router)
app.include_router(health.router)
