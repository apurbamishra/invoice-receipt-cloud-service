from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health", tags=["Service"])
async def health(request: Request) -> dict[str, str]:
    """Report the running service identity without querying external systems."""
    return {
        "status": "ok",
        "service": request.app.title,
        "version": request.app.version,
    }
