"""Modo video largo: línea de tiempo, capítulos, subtítulos, runner, API y render real con FFmpeg."""

import asyncio
import json
import shutil
import subprocess
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.tools.base import ClipSpec, ImageOverlaySpec, Sentence, ToolError
from app.agent.tools.ffmpeg import FFmpegRenderer, write_chapters_ffmetadata
from app.agent.tools.presets import FramingMode
from app.agent.tools.subtitles import write_timeline_subtitles_ass
from app.agent.tools.timeline import TimelineSegment, build_timeline, source_to_timeline
from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.services.container import get_event_bus, get_flow_service
from app.services.event_bus import FlowEventBus
from app.services.flow_runner import FlowRunner
from app.services.flow_service import FlowService
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers, create_test_user

FAKE_MP4 = b"fake-mp4-bytes"
SEGMENTS = [("Introducción", 2.0, 12.0), ("Ejemplo práctico", 15.0, 25.0), ("Cierre", 27.0, 30.0)]


class FakeDownloader:
    async def download(self, url: str, target_dir: Path) -> Path:
        target_dir.mkdir(parents=True, exist_ok=True)
        output = target_dir / "source.mp4"
        output.write_bytes(FAKE_MP4)
        return output


class FakeTranscriber:
    async def transcribe(self, media_path: Path, clip_id: str, language: str) -> list[Sentence]:
        return [
            Sentence(start=3.0, end=8.0, text="Bienvenidos al curso."),
            Sentence(start=16.0, end=22.0, text="Ahora un ejemplo práctico."),
            Sentence(start=28.0, end=29.0, text="Nos vemos."),
        ]


class FakeLongPlanner:
    async def plan(
        self,
        sentences: list[Sentence],
        instructions: str,
        target_sec: float,
        duration_sec: float,
    ) -> list[ClipSpec]:
        return [ClipSpec(title=title, start=start, end=end) for title, start, end in SEGMENTS]


class FakeLongRenderer:
    def __init__(self) -> None:
        self.concat_calls: list[dict[str, Any]] = []

    async def probe_duration(self, path: Path) -> float:
        return 30.0

    async def probe_size(self, path: Path) -> tuple[int, int]:
        return 1920, 1080

    async def cut(
        self,
        source: Path,
        start: float,
        end: float,
        output: Path,
        *,
        width: int | None = None,
        height: int | None = None,
        framing_mode: FramingMode = "blur_bg",
        subtitle_path: Path | None = None,
        image_overlays: list[ImageOverlaySpec] | None = None,
        audio_sfx: list[Any] | None = None,
        on_progress: Callable[[float], Awaitable[None]] | None = None,
    ) -> Path:
        raise AssertionError("El modo video largo no debe llamar a cut()")

    async def concat_segments(
        self,
        source: Path,
        output: Path,
        *,
        timeline: list[TimelineSegment],
        transition: str,
        transition_sec: float,
        subtitle_path: Path | None = None,
        image_overlays: list[ImageOverlaySpec] | None = None,
        audio_sfx: list[Any] | None = None,
        chapters: list[tuple[str, float, float]] | None = None,
        on_progress: Callable[[float], Awaitable[None]] | None = None,
    ) -> Path:
        self.concat_calls.append(
            {
                "timeline": timeline,
                "transition": transition,
                "subtitle_path": subtitle_path,
                "chapters": chapters,
            }
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"long")
        if on_progress is not None:
            await on_progress(100.0)
        return output


def test_build_timeline_cut_has_no_overlap() -> None:
    timeline, total = build_timeline(SEGMENTS, "cut")

    assert [seg.timeline_start for seg in timeline] == pytest.approx([0.0, 10.0, 20.0])
    assert total == pytest.approx(10.0 + 10.0 + 3.0)


def test_build_timeline_crossfade_overlaps_each_join() -> None:
    timeline, total = build_timeline(SEGMENTS, "crossfade", transition_sec=0.5)

    assert [seg.timeline_start for seg in timeline] == pytest.approx([0.0, 9.5, 19.0])
    assert total == pytest.approx(23.0 - 2 * 0.5)


def test_build_timeline_fade_black_keeps_full_length() -> None:
    timeline, total = build_timeline(SEGMENTS, "fade_black", transition_sec=0.5)

    assert [seg.timeline_start for seg in timeline] == pytest.approx([0.0, 10.0, 20.0])
    assert total == pytest.approx(23.0)


def test_source_to_timeline_maps_only_inside_segments() -> None:
    timeline, _ = build_timeline(SEGMENTS, "cut")

    assert source_to_timeline(timeline, 16.0) == pytest.approx(11.0)
    assert source_to_timeline(timeline, 28.0) == pytest.approx(21.0)
    assert source_to_timeline(timeline, 13.0) is None


def test_chapters_ffmetadata_escapes_special_characters(tmp_path: Path) -> None:
    path = write_chapters_ffmetadata(tmp_path / "chapters.ffmeta", [("Precio = 10; #1", 0.0, 12.5)])

    content = path.read_text(encoding="utf-8")
    assert content.startswith(";FFMETADATA1")
    assert "TIMEBASE=1/1000" in content
    assert "START=0" in content
    assert "END=12500" in content
    assert r"title=Precio \= 10\; \#1" in content


def test_timeline_subtitles_are_shifted_into_the_joined_timeline(tmp_path: Path) -> None:
    timeline, _ = build_timeline(SEGMENTS, "crossfade", transition_sec=0.5)
    sentences = [Sentence(start=16.0, end=22.0, text="Ahora un ejemplo práctico.")]

    ass = write_timeline_subtitles_ass(
        sentences,
        timeline=timeline,
        width=1920,
        height=1080,
        output_path=tmp_path / "long.ass",
    )

    assert ass is not None
    content = ass.read_text(encoding="utf-8")
    # Segmento 2 empieza en 9.5 s de la línea de tiempo y el diálogo empieza 1 s dentro del original (16 - 15).
    assert "Dialogue: 0,0:00:10.50,0:00:16.50" in content


@pytest.fixture
async def session_factory(tmp_path: Path) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'long.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


def build_long_runner(
    session_factory: async_sessionmaker[AsyncSession],
    bus: FlowEventBus,
    storage_dir: Path,
    renderer: Any,
) -> FlowRunner:
    return FlowRunner(
        session_factory=session_factory,
        bus=bus,
        downloader=FakeDownloader(),
        transcriber=FakeTranscriber(),
        planner=None,  # type: ignore[arg-type]
        renderer=renderer,
        storage_dir=storage_dir,
        long_planner=FakeLongPlanner(),
    )


async def test_long_form_runner_persists_segments_and_one_render(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    renderer = FakeLongRenderer()
    runner = build_long_runner(session_factory, FlowEventBus(), tmp_path / "storage", renderer)
    async with session_factory() as session:
        run = await FlowRepository().create_run(
            session,
            source_url="upload://curso.mp4",
            instructions="Une las partes clave del curso",
            max_clips=3,
            mode="long_form",
            target_minutes=10,
            transition="crossfade",
        )
        run_id = run.id

    await runner.execute(run_id)

    async with session_factory() as session:
        flow_run = await FlowRepository().get_run(session, run_id)
        segments = await FlowRepository().list_segments(session, run_id)
    assert flow_run is not None
    assert flow_run.status == "completed"
    assert [seg.title for seg in segments] == [title for title, _, _ in SEGMENTS]
    assert [seg.order_index for seg in segments] == [1, 2, 3]

    assert len(renderer.concat_calls) == 1
    call = renderer.concat_calls[0]
    assert call["transition"] == "crossfade"
    assert [chapter[0] for chapter in call["chapters"]] == [title for title, _, _ in SEGMENTS]
    assert call["chapters"][1][1] == pytest.approx(9.5)
    assert call["subtitle_path"] is not None

    async with session_factory() as session:
        renders = [render for render in await RenderRepository().list_all(session) if render.run_id == run_id]
    assert len(renders) == 1
    assert renders[0].kind == "long_form"
    assert renders[0].end_sec == pytest.approx(23.0 - 2 * 0.5)


async def test_long_form_upload_api_returns_mode_and_segments(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'api.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
    )
    bus = FlowEventBus()
    runner = build_long_runner(session_factory, bus, tmp_path / "storage", FakeLongRenderer())
    service = FlowService(runner=runner)
    app = create_app(settings=settings)

    async with session_factory() as session:
        user = await create_test_user(session)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_flow_service] = lambda: service
    app.dependency_overrides[get_event_bus] = lambda: bus

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://testserver",
            headers=bearer_headers(user),
        ) as client:
            response = await client.post(
                "/api/flows/run-upload",
                data={
                    "instructions": "Une las partes clave del curso",
                    "max_clips": "1",
                    "mode": "long_form",
                    "target_minutes": "15",
                    "transition": "fade_black",
                },
                files={"video": ("curso.mp4", FAKE_MP4, "video/mp4")},
            )
            assert response.status_code == 202
            body = response.json()
            assert body["mode"] == "long_form"
            assert body["target_minutes"] == 15
            assert body["transition"] == "fade_black"

            detail: dict[str, Any] = {}
            for _ in range(200):
                detail = (await client.get(f"/api/flows/{body['id']}")).json()
                if detail["run"]["status"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(0.05)
            assert detail["run"]["status"] == "completed"
            assert [seg["title"] for seg in detail["segments"]] == [title for title, _, _ in SEGMENTS]

            renders = (await client.get("/api/renders")).json()
            assert len(renders) == 1
            assert renders[0]["kind"] == "long_form"

            invalid = await client.post(
                "/api/flows/run-upload",
                data={
                    "instructions": "Une las partes clave del curso",
                    "max_clips": "1",
                    "mode": "long_form",
                    "target_minutes": "7",
                },
                files={"video": ("curso.mp4", FAKE_MP4, "video/mp4")},
            )
            assert invalid.status_code == 422
    finally:
        await engine.dispose()


def _ffprobe_json(path: Path) -> dict[str, Any]:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:chapter=start_time,end_time",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="requiere FFmpeg")
@pytest.mark.parametrize(
    ("transition", "expected_duration"),
    [("cut", 20.0), ("crossfade", 19.5), ("fade_black", 20.0)],
)
async def test_concat_segments_renders_real_video_with_chapters(
    tmp_path: Path,
    transition: str,
    expected_duration: float,
) -> None:
    source = tmp_path / "source.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=25:duration=40",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=40",
            "-c:v",
            "libopenh264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(source),
        ],
        check=True,
    )
    segments = [("Primera parte", 2.0, 12.0), ("Segunda parte", 20.0, 30.0)]
    timeline, total = build_timeline(segments, transition, transition_sec=0.5)  # type: ignore[arg-type]
    assert total == pytest.approx(expected_duration)

    output = tmp_path / "out" / "long.mp4"
    renderer = FFmpegRenderer(ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe", video_encoder="libopenh264")
    await renderer.concat_segments(
        source,
        output,
        timeline=timeline,
        transition=transition,  # type: ignore[arg-type]
        transition_sec=0.5,
        chapters=[(seg.title, seg.timeline_start, seg.timeline_end) for seg in timeline],
    )

    assert output.is_file()
    probe = _ffprobe_json(output)
    assert float(probe["format"]["duration"]) == pytest.approx(expected_duration, abs=0.15)
    chapters = probe["chapters"]
    assert len(chapters) == 2
    assert float(chapters[1]["start_time"]) == pytest.approx(timeline[1].timeline_start, abs=0.05)
    assert not list((tmp_path / "out").glob("*.chapters.ffmeta"))


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="requiere FFmpeg")
async def test_concat_segments_rejects_source_without_audio(tmp_path: Path) -> None:
    silent = tmp_path / "silent.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=25:duration=12",
            "-c:v",
            "libopenh264",
            "-pix_fmt",
            "yuv420p",
            str(silent),
        ],
        check=True,
    )
    renderer = FFmpegRenderer(ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe", video_encoder="libopenh264")
    timeline, _ = build_timeline([("Solo video", 1.0, 11.0)], "cut")

    with pytest.raises(ToolError, match="pista de audio"):
        await renderer.concat_segments(
            silent, tmp_path / "out.mp4", timeline=timeline, transition="cut", transition_sec=0.5
        )
