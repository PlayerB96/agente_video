from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers, create_test_user


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture
async def client(
    db_session: AsyncSession,
    tmp_path: Path,
) -> AsyncGenerator[AsyncClient, None]:
    test_settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
    )
    user = await create_test_user(db_session)
    app = create_app(settings=test_settings)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=bearer_headers(user),
    ) as async_client:
        yield async_client
