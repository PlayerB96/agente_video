"""Tests de compartir renders a YouTube (SEO + upload) con mocks."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.orchestrator.youtube_seo_planner import YouTubeSeoDraft
from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.core.security import hash_password
from app.db.base import Base
from app.main import create_app
from app.models.flow import Render
from app.models.social import SocialAccount
from app.models.user import User
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.services.container import get_youtube_share_service
from app.services.social_service import SocialService
from app.services.token_crypto import TokenCrypto
from app.services.youtube_oauth import YouTubeOAuthClient
from app.services.youtube_share_service import YouTubeShareService
from app.services.youtube_upload import YouTubeUploader, YouTubeUploadResult
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers

FERNET_KEY = Fernet.generate_key().decode()


class FakeSeoPlanner:
    async def suggest(self, **kwargs: Any) -> YouTubeSeoDraft:
        fmt = kwargs.get("share_format", "video")
        chapters = kwargs.get("chapters_block") or ""
        description = "Descripción SEO de prueba.\n\nSuscríbete."
        if chapters:
            description = f"{description}\n\n{chapters}"
        if fmt == "shorts":
            description = f"{description}\n\n#Shorts"
        return YouTubeSeoDraft(
            title="Título SEO de prueba",
            description=description,
            tags=["curso", "tutorial", "python", "tips", "youtube", "seo", "aprendizaje", "video"],
        )


@pytest.fixture
async def share_env(
    tmp_path: Path,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession], SocialService, YouTubeUploader], None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'share.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
        google_client_id="cid",
        google_client_secret="csec",
        google_redirect_uri="http://127.0.0.1:8000/api/social/youtube/callback",
        token_encryption_key=FERNET_KEY,
        openai_api_key="sk-test",
    )
    oauth = YouTubeOAuthClient(client_id="cid", client_secret="csec", redirect_uri=settings.google_redirect_uri)
    crypto = TokenCrypto(FERNET_KEY)
    social = SocialService(settings=settings, oauth=oauth, crypto=crypto)
    uploader = YouTubeUploader()
    share = YouTubeShareService(
        social=social,
        seo_planner=FakeSeoPlanner(),
        uploader=uploader,
    )
    app = create_app(settings=settings)

    async with session_factory() as session:
        user = User(username="admin", password_hash=hash_password("secret123"))
        session.add(user)
        await session.commit()
        await session.refresh(user)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_youtube_share_service] = lambda: share

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=bearer_headers(user),
    ) as client:
        yield client, session_factory, social, uploader
    await engine.dispose()


async def _seed(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    *,
    platform: str = "youtube_shorts",
    mode: str = "clips",
    with_thumb: bool = True,
) -> tuple[int, int]:
    video_path = tmp_path / "storage" / "renders" / "run1" / "clip-01.mp4"
    video_path.parent.mkdir(parents=True, exist_ok=True)
    video_path.write_bytes(b"fake-mp4")
    thumb_path = tmp_path / "storage" / "renders" / "run1" / "thumb.png"
    if with_thumb:
        thumb_path.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    async with session_factory() as session:
        user = (await session.execute(select(User).limit(1))).scalar_one()
        crypto = TokenCrypto(FERNET_KEY)
        account = SocialAccount(
            user_id=user.id,
            provider="youtube",
            external_account_id="UCtest",
            display_name="Canal",
            handle="@canal",
            channel_url="https://www.youtube.com/channel/UCtest",
            avatar_url=None,
            access_token_enc=crypto.encrypt("access-old"),
            refresh_token_enc=crypto.encrypt("refresh-ok"),
            token_expires_at=datetime.now(UTC) - timedelta(minutes=5),
            scopes="youtube.upload",
            status="connected",
        )
        session.add(account)
        await session.commit()
        await session.refresh(account)

        run = await FlowRepository().create_run(
            session,
            user_id=user.id,
            source_url="upload://demo.mp4",
            instructions="Explica conceptos clave de seguridad",
            max_clips=1,
            platform=platform,
            mode=mode,
        )
        if mode == "long_form":
            await FlowRepository().add_segments(
                session,
                run.id,
                [("Intro", 0.0, 5.0), ("Ataques", 5.0, 20.0), ("Defensa", 20.0, 40.0)],
            )
        render = await RenderRepository().create(
            session,
            Render(
                run_id=run.id,
                title="Seguridad en PHP",
                file_path=str(video_path),
                start_sec=0.0,
                end_sec=45.0 if mode == "long_form" else 30.0,
                size_bytes=8,
                kind="long_form" if mode == "long_form" else "clip",
                thumbnail_path=str(thumb_path) if with_thumb else None,
            ),
        )
        return render.id, account.id


async def test_suggest_youtube_share_seo(share_env: tuple[Any, ...], tmp_path: Path) -> None:
    client, session_factory, _, _ = share_env
    render_id, _ = await _seed(session_factory, tmp_path, platform="youtube_shorts")

    response = await client.post(f"/api/renders/{render_id}/share/youtube/suggest", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["title"].startswith("Título SEO de prueba")
    assert "#Shorts" in body["title"]
    assert "Suscríbete" in body["description"]
    assert body["suggested_format"] == "shorts"
    assert len(body["tags"]) >= 5
    assert body["platform"] == "youtube_shorts"


async def test_share_youtube_refreshes_token_and_uploads(
    share_env: tuple[Any, ...],
    tmp_path: Path,
) -> None:
    client, session_factory, social, uploader = share_env
    render_id, account_id = await _seed(session_factory, tmp_path, platform="youtube_landscape", mode="long_form")

    refreshed = MagicMock()
    refreshed.access_token = "access-new"
    refreshed.refresh_token = "refresh-ok"
    refreshed.expires_at = datetime.now(UTC) + timedelta(hours=1)
    refreshed.scopes = "youtube.upload"

    social._oauth.refresh_access_token = AsyncMock(return_value=refreshed)  # type: ignore[union-attr]
    uploader.upload_video = AsyncMock(  # type: ignore[method-assign]
        return_value=YouTubeUploadResult(
            video_id="abc123",
            watch_url="https://www.youtube.com/watch?v=abc123",
            privacy_status="private",
        )
    )
    uploader.wait_until_processed = AsyncMock()  # type: ignore[method-assign]
    uploader.set_thumbnail = AsyncMock()  # type: ignore[method-assign]

    response = await client.post(
        f"/api/renders/{render_id}/share/youtube",
        json={
            "account_id": account_id,
            "format": "video",
            "title": "Mi video SEO",
            "description": "Desc con minutos clave",
            "tags": ["php", "seguridad"],
            "privacy_status": "private",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["video_id"] == "abc123"
    assert body["watch_url"].endswith("abc123")
    assert body["thumbnail_uploaded"] is True
    assert body["thumbnail_error"] is None
    social._oauth.refresh_access_token.assert_awaited()  # type: ignore[union-attr]
    uploader.upload_video.assert_awaited()
    uploader.wait_until_processed.assert_awaited()
    uploader.set_thumbnail.assert_awaited()

    async with session_factory() as session:
        from app.models.flow import Render

        saved = await session.get(Render, render_id)
        assert saved is not None
        assert saved.youtube_video_id == "abc123"
        assert saved.youtube_url and saved.youtube_url.endswith("abc123")
        assert saved.youtube_published_at is not None


async def test_mark_youtube_published_without_reupload(
    share_env: tuple[Any, ...],
    tmp_path: Path,
) -> None:
    client, session_factory, _, _ = share_env
    render_id, _ = await _seed(session_factory, tmp_path, platform="youtube_shorts")

    response = await client.post(
        f"/api/renders/{render_id}/share/youtube/mark",
        json={"watch_url": "https://www.youtube.com/shorts/XZLsweTest01"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["youtube_video_id"] == "XZLsweTest01"
    assert body["youtube_url"] == "https://www.youtube.com/shorts/XZLsweTest01"
    assert body["youtube_published_at"] is not None


async def test_share_youtube_missing_account(share_env: tuple[Any, ...], tmp_path: Path) -> None:
    client, session_factory, _, _ = share_env
    render_id, _ = await _seed(session_factory, tmp_path)

    response = await client.post(
        f"/api/renders/{render_id}/share/youtube",
        json={
            "account_id": 9999,
            "format": "shorts",
            "title": "x",
            "description": "y",
            "tags": ["a"],
            "privacy_status": "private",
        },
    )
    assert response.status_code == 404


async def test_list_renders_includes_platform_mode(share_env: tuple[Any, ...], tmp_path: Path) -> None:
    client, session_factory, _, _ = share_env
    await _seed(session_factory, tmp_path, platform="youtube_shorts", mode="clips")
    response = await client.get("/api/renders")
    assert response.status_code == 200
    items = response.json()
    assert items
    assert items[0]["platform"] == "youtube_shorts"
    assert items[0]["mode"] == "clips"


def test_build_chapters_and_shorts_markers() -> None:
    from app.services.youtube_upload import build_chapters_block, detect_image_content_type, ensure_shorts_markers

    block = build_chapters_block([("Intro", 0.0), ("Ataque", 12.5)], duration_sec=40)
    assert "0:00 Introducción" in block
    assert "0:12 Ataque" in block

    title, desc = ensure_shorts_markers("Clip", "Hola", share_format="shorts")
    assert "#Shorts" in title
    assert "#Shorts" in desc

    assert detect_image_content_type(b"\x89PNG\r\n\x1a\nfake") == "image/png"
    assert detect_image_content_type(b"\xff\xd8\xff\xe0fake") == "image/jpeg"
