from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings


def ensure_storage_dirs(settings: Settings) -> None:
    """Garantiza que existan los directorios locales de almacenamiento."""
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    for subdir in settings.storage_subdirs:
        subdir.mkdir(parents=True, exist_ok=True)


def create_engine_from_settings(settings: Settings) -> AsyncEngine:
    ensure_storage_dirs(settings)
    return create_async_engine(
        settings.database_url,
        echo=settings.app_env == "development",
        future=True,
    )


_settings = get_settings()
engine: AsyncEngine = create_engine_from_settings(_settings)
AsyncSessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def dispose_engine() -> None:
    """Cierra el pool de conexiones al apagar la aplicación."""
    await engine.dispose()
