from fastapi import APIRouter

router = APIRouter(tags=["Health"])


@router.get("/health", operation_id="getHealth", summary="Estado del servicio")
async def health() -> dict[str, str]:
    return {"status": "ok"}
