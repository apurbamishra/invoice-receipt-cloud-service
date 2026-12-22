from fastapi import APIRouter, Request

from app.models.health import HealthResponse

router = APIRouter()


@router.get("/health", tags=["Service"])
async def health(request: Request) -> HealthResponse:
    """Report the running service identity without querying external systems."""
    return HealthResponse(status="ok", service=request.app.title, version=request.app.version)
