"""InvoiceCloud ASGI application."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.routes import calculations, health, invoices, pages
from app.security import protect
from app.storage.errors import InvoiceConflict, InvoiceNotFound, StorageError

app = FastAPI(
    title="InvoiceCloud",
    description="Invoice and Receipt Generation Cloud Service",
    version="0.1.0",
)

app.middleware("http")(protect)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(pages.router)
app.include_router(health.router)
app.include_router(calculations.router)
app.include_router(invoices.router)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    # Avoid echoing personal details or non-JSON values such as NaN in errors.
    detail = [
        {key: error[key] for key in ("loc", "msg", "type")}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(StorageError)
async def storage_error(request: Request, exc: StorageError):
    code, message = 503, "Invoice storage is unavailable. Please try again."
    if isinstance(exc, InvoiceNotFound):
        code, message = 404, "Invoice not found."
    elif isinstance(exc, InvoiceConflict):
        code, message = 409, "Conflicting save. Check Invoice History before retrying."
    return JSONResponse(status_code=code, content={"detail": message})
