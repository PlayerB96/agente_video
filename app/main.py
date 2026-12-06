from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.db.session import dispose_engine, ensure_storage_dirs
from app.routers import api_router
from app.services.auth_service import AuthService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings: Settings = app.state.settings
    ensure_storage_dirs(settings)
    # Aprovisiona el único usuario si AUTH_BOOTSTRAP_* está definido y no hay filas.
    if settings.app_env != "test":
        boot_engine = create_async_engine(str(settings.database_url), future=True)
        factory = async_sessionmaker(boot_engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                await AuthService(settings=settings).bootstrap_if_needed(session)
        finally:
            await boot_engine.dispose()
    yield
    await dispose_engine()


def _mount_frontend_spa(app: FastAPI, dist_dir: Path) -> None:
    """Sirve el build compilado de Vue 3 (modo todo-en-uno) si existe frontend/dist."""
    resolved_dist = dist_dir.resolve()
    index_file = resolved_dist / "index.html"
    if not index_file.is_file():
        return

    assets_dir = resolved_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = (resolved_dist / full_path).resolve()
        if full_path and candidate.is_file() and resolved_dist in candidate.parents:
            return FileResponse(candidate)

        return FileResponse(index_file)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        lifespan=lifespan,
    )
    application.state.settings = app_settings

    if app_settings.app_env == "development":
        application.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    application.include_router(api_router)
    _mount_frontend_spa(application, app_settings.frontend_dist_dir)

    return application


app = create_app()
