from fastapi import APIRouter

from app.core.dependencies import AppSettings, DbSession
from app.schemas.health import HealthResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Estado de salud del sistema")
async def health_check(session: DbSession, settings: AppSettings) -> HealthResponse:
    service = HealthService(settings=settings)
    return await service.get_health(session=session)
