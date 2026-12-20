"""Tests del submódulo de miniaturas Nivel 2: compositor, servicio, API, R2 y borrado en cascada."""

import io
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.tools.thumbnail import (
    THUMB_H,
    THUMB_W,
    VERTICAL_THUMB_H,
    VERTICAL_THUMB_W,
    ThumbnailTemplate,
    compose_thumbnail,
    parse_headline_tokens,
)
from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from app.models.flow import Render
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.services.container import get_render_service, get_thumbnail_service
from app.services.render_service import RenderService
from app.services.thumbnail_service import ThumbnailService
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers, create_test_user


def _make_png_bytes(
    size: tuple[int, int] = (320, 320),
    color: tuple[int, int, int, int] = (16, 185, 129, 255),
) -> bytes:
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((20, 20, size[0] - 20, size[1] - 20), fill=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class FakeFrameExtractor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, float]] = []

    async def extract_frame(self, source: str | Path, timestamp_sec: float, output: Path) -> Path:
        self.calls.append((str(source), timestamp_sec))
        output.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (1280, 720), (30, 40, 60))
        img.save(output, format="PNG")
        return output


class FakeBgRemover:
    def __init__(self) -> None:
        self.calls = 0

    async def remove(self, image: Image.Image) -> Image.Image:
        self.calls += 1
        out = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(out)
        w, h = image.size
        draw.ellipse((w // 4, h // 8, 3 * w // 4, h - 10), fill=(220, 170, 140, 255))
        return out


class FakeThumbnailPlanner:
    async def suggest(
        self,
        *,
        title: str,
        instructions: str,
        segment_titles: list[str] | None = None,
    ) -> list[str]:
        return [
            "LO *PRIMERO* QUE MIRO",
            "ERROR *CRÍTICO* EN CÓDIGO",
            "HAZ ESTO *HOY*",
        ]


class FakeObjectStorage:
    def __init__(self) -> None:
        self.uploaded: dict[str, bytes] = {}
        self.deleted: list[str] = []

    async def upload_file(self, local_path: Path, key: str, content_type: str = "video/mp4") -> str:
        self.uploaded[key] = local_path.read_bytes()
        return f"https://cdn.example.r2.dev/{key}"

    async def delete_object(self, key: str) -> None:
        self.deleted.append(key)
        self.uploaded.pop(key, None)

    async def head_bucket(self) -> bool:
        return True


def test_parse_headline_tokens_identifies_highlighted_words() -> None:
    tokens = parse_headline_tokens("Lo *primero que* miro hoy")

    assert [(t.text, t.highlighted) for t in tokens] == [
        ("LO", False),
        ("PRIMERO", True),
        ("QUE", True),
        ("MIRO", False),
        ("HOY", False),
    ]


def test_has_visible_subject_rejects_empty_cutout() -> None:
    empty = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    solid = Image.new("RGBA", (200, 200), (10, 20, 30, 255))
    assert ThumbnailService._has_visible_subject(empty) is False
    assert ThumbnailService._has_visible_subject(solid) is True


def test_detect_webcam_rect_finds_bottom_overlay() -> None:
    from app.agent.tools.presenter import detect_webcam_rect

    frame = Image.new("RGB", (1920, 1080), (18, 18, 20))
    ImageDraw.Draw(frame).rectangle((796, 848, 1168, 1054), fill=(120, 96, 88))
    box = detect_webcam_rect(frame)
    assert box is not None
    left, top, right, bottom = box
    assert 780 <= left <= 810
    assert 840 <= top <= 860
    assert 1150 <= right <= 1180
    assert 1040 <= bottom <= 1060


def test_score_presenter_frame_prefers_visible_person() -> None:
    from app.agent.tools.presenter import crop_presenter, score_presenter_frame

    frame = Image.new("RGBA", (640, 360), (12, 12, 14, 255))
    cutout = Image.new("RGBA", (640, 360), (0, 0, 0, 0))
    ImageDraw.Draw(frame).rectangle((260, 220, 380, 340), fill=(210, 160, 140, 255))
    ImageDraw.Draw(cutout).ellipse((270, 230, 370, 335), fill=(210, 160, 140, 255))

    empty = Image.new("RGBA", (640, 360), (0, 0, 0, 0))
    assert score_presenter_frame(frame, cutout) > score_presenter_frame(frame, empty)
    cropped = crop_presenter(frame, cutout)
    assert cropped.size[0] > 0 and cropped.size[1] > 0


def test_cutout_preserves_aspect_rejects_squashed_logo() -> None:
    original = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
    ImageDraw.Draw(original).rectangle((10, 20, 390, 100), fill=(20, 20, 20, 255))
    squashed = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
    ImageDraw.Draw(squashed).rectangle((10, 50, 390, 70), fill=(20, 20, 20, 255))
    assert ThumbnailService._cutout_preserves_aspect(original, original) is True
    assert ThumbnailService._cutout_preserves_aspect(original, squashed) is False


@pytest.mark.parametrize("template", ["split_highlight", "alert_banner", "clean_center", "frame_classic"])
def test_compose_thumbnail_renders_all_templates_at_1280x720(
    tmp_path: Path,
    template: ThumbnailTemplate,
) -> None:
    subject = Image.new("RGBA", (600, 700), (0, 0, 0, 0))
    ImageDraw.Draw(subject).ellipse((80, 40, 520, 680), fill=(210, 160, 130, 255))

    illustration = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
    ImageDraw.Draw(illustration).rounded_rectangle((10, 10, 210, 210), radius=24, fill=(59, 130, 246, 255))

    logo_path = tmp_path / "logo.png"
    Image.new("RGBA", (120, 120), (16, 185, 129, 255)).save(logo_path)

    out = tmp_path / f"{template}.png"
    compose_thumbnail(
        subject_image=subject,
        output_path=out,
        headline="LO *PRIMERO* QUE MIRO",
        template=template,
        subject_is_cutout=template != "frame_classic",
        illustration_image=illustration,
        illustration_position="bottom_left",
        illustration_scale_pct=22,
        logo_path=logo_path,
    )

    assert out.is_file()
    with Image.open(out) as rendered:
        assert rendered.size == (THUMB_W, THUMB_H)
        assert rendered.format == "PNG"


def test_compose_thumbnail_with_video_frame_background(tmp_path: Path) -> None:
    subject = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    ImageDraw.Draw(subject).rectangle((20, 40, 380, 160), fill=(20, 20, 20, 255))
    background = Image.new("RGB", (720, 1280), (30, 80, 140))

    out = tmp_path / "frame-bg.png"
    compose_thumbnail(
        subject_image=subject,
        output_path=out,
        headline="API *KEY*",
        template="alert_banner",
        subject_is_cutout=False,
        orientation="portrait",
        background_image=background,
    )

    with Image.open(out) as rendered:
        assert rendered.size == (VERTICAL_THUMB_W, VERTICAL_THUMB_H)


@pytest.mark.parametrize("template", ["split_highlight", "alert_banner", "clean_center", "frame_classic"])
def test_compose_thumbnail_renders_all_templates_at_1080x1920_portrait(
    tmp_path: Path,
    template: ThumbnailTemplate,
) -> None:
    subject = Image.new("RGBA", (600, 900), (0, 0, 0, 0))
    ImageDraw.Draw(subject).ellipse((80, 40, 520, 860), fill=(210, 160, 130, 255))

    out = tmp_path / f"{template}-portrait.png"
    compose_thumbnail(
        subject_image=subject,
        output_path=out,
        headline="LO *PRIMERO* QUE MIRO",
        template=template,
        subject_is_cutout=template != "frame_classic",
        orientation="portrait",
    )

    assert out.is_file()
    with Image.open(out) as rendered:
        assert rendered.size == (VERTICAL_THUMB_W, VERTICAL_THUMB_H)
        assert rendered.format == "PNG"


@pytest.fixture
async def thumb_env(
    tmp_path: Path,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession], FakeBgRemover, FakeObjectStorage], None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'thumbs.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    extractor = FakeFrameExtractor()
    remover = FakeBgRemover()
    storage = FakeObjectStorage()

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
    )
    thumb_service = ThumbnailService(
        storage_dir=tmp_path / "storage",
        frame_extractor=extractor,
        bg_remover=remover,
        planner=FakeThumbnailPlanner(),
        object_storage=storage,
    )
    render_service = RenderService(object_storage=storage)

    app = create_app(settings=settings)

    async with session_factory() as session:
        user = await create_test_user(session)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_thumbnail_service] = lambda: thumb_service
    app.dependency_overrides[get_render_service] = lambda: render_service

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(
            transport=transport,
            base_url="http://testserver",
            headers=bearer_headers(user),
        ) as client:
            yield client, session_factory, remover, storage
    finally:
        await engine.dispose()


async def _seed_render(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    *,
    storage_key: str | None = "renders/run1/clip-01.mp4",
    public_url: str | None = "https://cdn.example.r2.dev/renders/run1/clip-01.mp4",
) -> int:
    video_path = tmp_path / "storage" / "renders" / "run1" / "clip-01.mp4"
    video_path.parent.mkdir(parents=True, exist_ok=True)
    video_path.write_bytes(b"mp4")
    async with session_factory() as session:
        from sqlalchemy import select

        from app.models.user import User

        user = (await session.execute(select(User).order_by(User.id.asc()).limit(1))).scalar_one()
        run = await FlowRepository().create_run(
            session,
            user_id=user.id,
            source_url="upload://curso.mp4",
            instructions="Curso de PHP y seguridad",
            max_clips=1,
        )
        render = await RenderRepository().create(
            session,
            Render(
                run_id=run.id,
                title="PHP Hackeado",
                file_path=str(video_path),
                storage_key=storage_key,
                public_url=public_url,
                start_sec=0.0,
                end_sec=45.0,
                size_bytes=3,
            ),
        )
        return render.id


async def test_thumbnail_api_generate_suggest_delete_and_cascade_r2(
    thumb_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], FakeBgRemover, FakeObjectStorage],
    tmp_path: Path,
) -> None:
    client, session_factory, remover, storage = thumb_env
    render_id = await _seed_render(session_factory, tmp_path)

    # 1. Sugerencias con IA
    suggest_res = await client.post(f"/api/renders/{render_id}/thumbnail/suggest")
    assert suggest_res.status_code == 200
    assert len(suggest_res.json()["suggestions"]) == 3

    # 2. Generar miniatura Nivel 2 (recorte + ilustración + fotograma de fondo)
    gen_res = await client.post(
        f"/api/renders/{render_id}/thumbnail",
        data={
            "template": "alert_banner",
            "headline": "PHP *HACKEADO*",
            "timestamp_sec": "4.5",
            "remove_bg": "true",
            "show_logo": "true",
            "use_frame_bg": "true",
            "illustration_position": "bottom_left",
            "illustration_scale_pct": "26",
        },
        files={"illustration_image": ("icon.png", _make_png_bytes(), "image/png")},
    )
    assert gen_res.status_code == 200
    body = gen_res.json()
    assert body["thumbnail_config"]["use_frame_bg"] is True
    assert body["thumbnail_url"].startswith("https://cdn.example.r2.dev/thumbnails/")
    assert body["thumbnail_config"]["template"] == "alert_banner"
    assert body["thumbnail_config"]["headline"] == "PHP *HACKEADO*"
    assert remover.calls >= 1
    assert len(storage.uploaded) == 1

    # 3. GET redirige a R2 cuando la miniatura está en la nube
    get_res = await client.get(f"/api/renders/{render_id}/thumbnail", follow_redirects=False)
    assert get_res.status_code == 307
    assert get_res.headers["location"] == body["thumbnail_url"]

    # 4. Borrar el Render completo limpia tanto el video como la miniatura en R2
    del_render = await client.delete(f"/api/renders/{render_id}")
    assert del_render.status_code == 204
    assert "renders/run1/clip-01.mp4" in storage.deleted
    assert any(key.startswith("thumbnails/") for key in storage.deleted)


async def test_delete_thumbnail_only_preserves_render(
    thumb_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], FakeBgRemover, FakeObjectStorage],
    tmp_path: Path,
) -> None:
    client, session_factory, _, storage = thumb_env
    render_id = await _seed_render(session_factory, tmp_path)

    gen = await client.post(
        f"/api/renders/{render_id}/thumbnail",
        data={"template": "split_highlight", "headline": "LO *PRIMERO* QUE MIRO"},
        files={"subject_image": ("yo.png", _make_png_bytes((400, 400)), "image/png")},
    )
    assert gen.status_code == 200

    del_thumb = await client.delete(f"/api/renders/{render_id}/thumbnail")
    assert del_thumb.status_code == 204
    assert len(storage.uploaded) == 0

    renders = (await client.get("/api/renders")).json()
    assert len(renders) == 1
    assert renders[0]["thumbnail_url"] is None
