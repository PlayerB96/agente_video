from fastapi import APIRouter

from app.routers.auth import router as auth_router
from app.routers.flows import router as flows_router
from app.routers.health import router as health_router
from app.routers.renders import router as renders_router
from app.routers.settings import router as settings_router
from app.routers.social import router as social_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(flows_router)
api_router.include_router(renders_router)
api_router.include_router(settings_router)
api_router.include_router(social_router)
