"""Tests de login y aprovisionamiento de un solo usuario."""

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from app.services.auth_service import AuthService
from app.services.container import get_auth_service
from tests.auth_helpers import TEST_AUTH_SECRET, create_test_user


@pytest.fixture
async def auth_client(tmp_path: Path) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]], None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'auth.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
        provider_contact_email="player.b.1996@gmail.com",
    )
    service = AuthService(settings=settings)
    app = create_app(settings=settings)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_service] = lambda: service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, session_factory
    await engine.dispose()


async def test_auth_info_shows_provider_contact(
    auth_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = auth_client
    response = await client.get("/api/auth/info")
    assert response.status_code == 200
    body = response.json()
    assert body["registration_open"] is False
    assert body["provider_contact_email"] == "player.b.1996@gmail.com"
    assert "player.b.1996@gmail.com" in body["message"]


async def test_login_and_me(auth_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]]) -> None:
    client, session_factory = auth_client
    async with session_factory() as session:
        await create_test_user(session, username="solo", password="clave-segura")

    bad = await client.post("/api/auth/login", json={"username": "solo", "password": "mal"})
    assert bad.status_code == 401

    ok = await client.post("/api/auth/login", json={"username": "solo", "password": "clave-segura"})
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    assert ok.json()["user"]["username"] == "solo"

    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "solo"


async def test_bootstrap_creates_only_one_user(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'boot.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
        auth_bootstrap_username="proveedor",
        auth_bootstrap_password="bootstrap-pass",
    )
    service = AuthService(settings=settings)
    async with session_factory() as session:
        first = await service.bootstrap_if_needed(session)
        second = await service.bootstrap_if_needed(session)
    assert first is not None
    assert first.username == "proveedor"
    assert second is not None
    assert second.id == first.id
    await engine.dispose()
