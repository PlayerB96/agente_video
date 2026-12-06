from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.tools.base import ImageOverlaySpec, Sentence
from app.agent.tools.ffmpeg import build_video_filter
from app.agent.tools.subtitles import SubtitleStyle, hex_to_ass_color, write_clip_subtitles_ass
from app.agent.tools.triggers import match_keyword_rules
from app.agent.tools.youtube_card import render_youtube_subscribe_mov
from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from app.models.settings import KeywordRule
from app.services.container import get_settings_service
from app.services.settings_service import SettingsService
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers, create_test_user

FAKE_PNG = b"\x89PNG\r\n\x1a\nfake-png-content"


@pytest.fixture
async def settings_client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'settings.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
    )
    service = SettingsService(brand_dir=tmp_path / "storage" / "brand")
    app = create_app(settings=settings)

    async with session_factory() as session:
        user = await create_test_user(session)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_settings_service] = lambda: service

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=bearer_headers(user),
    ) as client:
        yield client
    await engine.dispose()


async def test_settings_brand_update_and_logo_lifecycle(settings_client: AsyncClient) -> None:
    initial = await settings_client.get("/api/settings")
    assert initial.status_code == 200
    body = initial.json()
    assert body["brand"]["font_family"] == "DejaVu Sans"
    assert len(body["available_fonts"]) > 0

    updated = await settings_client.put(
        "/api/settings",
        json={
            "logo_position": "bottom_left",
            "logo_scale_pct": 18,
            "logo_opacity": 0.85,
            "logo_always_visible": True,
            "font_family": "Cantarell",
            "font_size_vertical": 52,
            "font_size_horizontal": 42,
            "text_color": "#F8FAFC",
            "outline_color": "#111827",
            "primary_color": "#10B981",
            "accent_color": "#F59E0B",
            "banner_bg_color": "#09090B",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["font_family"] == "Cantarell"
    assert updated.json()["logo_always_visible"] is True

    uploaded = await settings_client.post(
        "/api/settings/logo",
        files={"file": ("mi-logo.png", FAKE_PNG, "image/png")},
    )
    assert uploaded.status_code == 200
    logo_url = uploaded.json()["logo_url"]
    assert logo_url is not None and logo_url.startswith("/api/settings/assets/logo-")

    asset = await settings_client.get(logo_url)
    assert asset.status_code == 200
    assert asset.content == FAKE_PNG

    removed = await settings_client.delete("/api/settings/logo")
    assert removed.status_code == 200
    assert removed.json()["logo_url"] is None


async def test_keyword_rules_crud_and_asset_upload(settings_client: AsyncClient) -> None:
    created = await settings_client.post(
        "/api/settings/rules",
        json={
            "enabled": True,
            "keywords": "suscríbete, canal",
            "action_type": "cta_banner",
            "display_text": "¡SUSCRÍBETE!",
            "position": "bottom",
            "duration_sec": 3.0,
            "animation": "slide_up",
        },
    )
    assert created.status_code == 201
    rule_id = created.json()["id"]

    updated = await settings_client.put(
        f"/api/settings/rules/{rule_id}",
        json={
            "enabled": True,
            "keywords": "comenta, comentarios",
            "action_type": "image_overlay",
            "display_text": "COMENTA",
            "position": "center",
            "duration_sec": 2.5,
            "animation": "pop",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["action_type"] == "image_overlay"

    with_asset = await settings_client.post(
        f"/api/settings/rules/{rule_id}/asset",
        files={"file": ("emoji.png", FAKE_PNG, "image/png")},
    )
    assert with_asset.status_code == 200
    assert with_asset.json()["asset_url"] is not None

    deleted = await settings_client.delete(f"/api/settings/rules/{rule_id}")
    assert deleted.status_code == 204
    assert (await settings_client.delete(f"/api/settings/rules/{rule_id}")).status_code == 404


def test_keyword_matcher_ignores_accents_and_case(tmp_path: Path) -> None:
    logo = tmp_path / "logo.png"
    logo.write_bytes(FAKE_PNG)
    rule = KeywordRule(
        id=1,
        enabled=True,
        keywords="suscríbete, dale like",
        action_type="cta_banner",
        display_text="¡SUSCRÍBETE!",
        asset_path=None,
        position="bottom",
        duration_sec=3.0,
        animation="slide_up",
    )
    sentences = [
        Sentence(start=5.0, end=9.0, text="Recuerda suscribete al canal ahora"),
        Sentence(start=10.0, end=12.0, text="Otra frase sin clave"),
    ]
    events = match_keyword_rules(sentences, [rule], clip_start=4.0, clip_end=15.0, logo_path=logo)
    assert len(events) == 1
    assert events[0].start_rel == pytest.approx(1.0)
    assert events[0].end_rel == pytest.approx(4.0)
    assert events[0].asset_path == logo


def test_ass_color_conversion_and_overlay_filter(tmp_path: Path) -> None:
    assert hex_to_ass_color("#10B981") == "&H0081B910"

    sub = write_clip_subtitles_ass(
        [Sentence(start=0.0, end=3.0, text="Hola mundo")],
        clip_start=0.0,
        clip_end=5.0,
        width=1080,
        height=1920,
        output_path=tmp_path / "styled.ass",
        style=SubtitleStyle(font_family="Cantarell", font_size_vertical=50, text_color="#10B981"),
    )
    assert sub is not None
    text = sub.read_text(encoding="utf-8")
    assert "Cantarell,50,&H0081B910" in text

    logo = tmp_path / "logo.png"
    logo.write_bytes(FAKE_PNG)
    graph, is_complex = build_video_filter(
        width=1080,
        height=1920,
        framing_mode="blur_bg",
        subtitle_path=sub,
        image_overlays=[
            ImageOverlaySpec(path=logo, position="top_right", scale_pct=14, opacity=0.9, start_sec=1.0, end_sec=4.0)
        ],
    )
    assert is_complex is True
    assert graph is not None
    assert "enable='between(t,1.00,4.00)'" in graph
    assert "ass='" in graph


async def test_youtube_subscribe_card_generates_transparent_mov(tmp_path: Path) -> None:
    out = await render_youtube_subscribe_mov(
        ffmpeg_bin="ffmpeg",
        output_path=tmp_path / "yt_card.mov",
        channel_name="Bryan Dev",
        channel_handle="@bryandev",
        logo_path=None,
        font_family="DejaVu Sans",
        primary_color="#10B981",
        duration_sec=1.2,
    )
    assert out.is_file()
    assert out.stat().st_size > 1000

    graph, is_complex = build_video_filter(
        width=1920,
        height=1080,
        framing_mode="blur_bg",
        subtitle_path=None,
        image_overlays=[
            ImageOverlaySpec(
                path=out,
                position="bottom",
                scale_pct=44,
                opacity=1.0,
                start_sec=2.0,
                end_sec=3.2,
                is_video=True,
            )
        ],
    )
    assert is_complex is True
    assert graph is not None
    assert "eof_action=pass" in graph
