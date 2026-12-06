"""Tests del módulo Redes (YouTube OAuth) con Google mockeado vía httpx."""

from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from app.services.container import get_social_service
from app.services.social_service import SocialService
from app.services.token_crypto import TokenCrypto
from app.services.youtube_oauth import YouTubeOAuthClient
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers, create_test_user

FERNET_KEY = Fernet.generate_key().decode()


def _json_response(payload: dict[str, Any], status_code: int = 200) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.text = str(payload)
    response.json.return_value = payload
    return response


@pytest.fixture
async def social_env(tmp_path: Path) -> AsyncGenerator[tuple[AsyncClient, SocialService], None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'social.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        frontend_base_url="http://127.0.0.1:5173",
        google_client_id="test-client-id",
        google_client_secret="test-client-secret",
        google_redirect_uri="http://127.0.0.1:8000/api/social/youtube/callback",
        token_encryption_key=FERNET_KEY,
        auth_secret_key=TEST_AUTH_SECRET,
    )
    oauth = YouTubeOAuthClient(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=settings.google_redirect_uri,
    )
    crypto = TokenCrypto(settings.token_encryption_key)
    service = SocialService(settings=settings, oauth=oauth, crypto=crypto)
    app = create_app(settings=settings)

    async with session_factory() as session:
        user = await create_test_user(session)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_social_service] = lambda: service

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=bearer_headers(user),
    ) as client:
        yield client, service
    await engine.dispose()


@pytest.fixture
def mock_google_http() -> Iterator[AsyncMock]:
    """Mockea httpx.AsyncClient usado por YouTubeOAuthClient."""

    token_payload = {
        "access_token": "access-abc",
        "refresh_token": "refresh-xyz",
        "expires_in": 3600,
        "scope": ("https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/youtube.upload"),
        "token_type": "Bearer",
    }
    channel_payload = {
        "items": [
            {
                "id": "UCtestchannel",
                "snippet": {
                    "title": "Canal Test",
                    "customUrl": "@canaltest",
                    "thumbnails": {
                        "default": {"url": "https://example.com/avatar.jpg"},
                    },
                },
            }
        ]
    }

    instance = AsyncMock()
    instance.__aenter__.return_value = instance
    instance.__aexit__.return_value = None

    async def post(url: str, *args: Any, **kwargs: Any) -> MagicMock:
        if "oauth2.googleapis.com/token" in url:
            return _json_response(token_payload)
        if "oauth2.googleapis.com/revoke" in url:
            return _json_response({}, status_code=200)
        return _json_response({"error": "unexpected"}, status_code=400)

    async def get(url: str, *args: Any, **kwargs: Any) -> MagicMock:
        if "youtube/v3/channels" in url:
            return _json_response(channel_payload)
        return _json_response({"error": "unexpected"}, status_code=400)

    instance.post.side_effect = post
    instance.get.side_effect = get

    with patch("app.services.youtube_oauth.httpx.AsyncClient", return_value=instance) as mocked:
        yield mocked


async def test_youtube_status_configured(social_env: tuple[AsyncClient, SocialService]) -> None:
    client, _ = social_env
    response = await client.get("/api/social/youtube/status")
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert "youtube/callback" in body["redirect_uri"]
    assert body["message"] is None


async def test_youtube_connect_returns_auth_url(social_env: tuple[AsyncClient, SocialService]) -> None:
    client, _ = social_env
    response = await client.get("/api/social/youtube/connect")
    assert response.status_code == 200
    auth_url = response.json()["auth_url"]
    parsed = urlparse(auth_url)
    assert parsed.netloc == "accounts.google.com"
    params = parse_qs(parsed.query)
    assert params["client_id"] == ["test-client-id"]
    assert "youtube.upload" in params["scope"][0]
    assert params["access_type"] == ["offline"]
    assert "state" in params


async def test_youtube_callback_lists_and_disconnect(
    social_env: tuple[AsyncClient, SocialService],
    mock_google_http: AsyncMock,
) -> None:
    client, service = social_env
    connect = await client.get("/api/social/youtube/connect")
    assert connect.status_code == 200
    auth_url = connect.json()["auth_url"]
    state = parse_qs(urlparse(auth_url).query)["state"][0]

    callback = await client.get(
        "/api/social/youtube/callback",
        params={"code": "auth-code-123", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "http://127.0.0.1:5173/redes?connected=youtube"

    listed = await client.get("/api/social/accounts")
    assert listed.status_code == 200
    accounts = listed.json()
    assert len(accounts) == 1
    assert accounts[0]["provider"] == "youtube"
    assert accounts[0]["external_account_id"] == "UCtestchannel"
    assert accounts[0]["display_name"] == "Canal Test"
    assert accounts[0]["handle"] == "@canaltest"
    assert accounts[0]["status"] == "connected"
    account_id = accounts[0]["id"]

    deleted = await client.delete(f"/api/social/accounts/{account_id}")
    assert deleted.status_code == 204

    empty = await client.get("/api/social/accounts")
    assert empty.json() == []


async def test_youtube_connect_requires_config(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'social_empty.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
        google_client_id="",
        google_client_secret="",
        token_encryption_key="",
    )
    service = SocialService(settings=settings, oauth=None, crypto=None)
    app = create_app(settings=settings)

    async with session_factory() as session:
        user = await create_test_user(session)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_social_service] = lambda: service

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=bearer_headers(user),
    ) as client:
        status = await client.get("/api/social/youtube/status")
        assert status.status_code == 200
        assert status.json()["configured"] is False
        assert "GOOGLE_CLIENT_ID" in (status.json()["message"] or "")

        connect = await client.get("/api/social/youtube/connect")
        assert connect.status_code == 503

    await engine.dispose()


async def test_token_crypto_roundtrip() -> None:
    crypto = TokenCrypto(FERNET_KEY)
    token = "refresh-secret-value"
    enc = crypto.encrypt(token)
    assert enc != token
    assert crypto.decrypt(enc) == token
