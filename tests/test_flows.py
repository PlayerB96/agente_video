import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.tools.base import ClipSpec, ImageOverlaySpec, Sentence, ToolError
from app.agent.tools.ffmpeg import build_video_filter, parse_progress_seconds
from app.agent.tools.presets import FramingMode, PlatformProfile
from app.agent.tools.subtitles import write_clip_subtitles_ass
from app.core.config import Settings, get_settings
from app.core.dependencies import get_db
from app.db.base import Base
from app.main import create_app
from app.repositories.flow_repository import FlowRepository
from app.services.container import get_event_bus, get_flow_service
from app.services.event_bus import GLOBAL_CHANNEL, FlowEventBus
from app.services.flow_runner import FlowRunner
from app.services.flow_service import FlowService
from app.services.render_service import RenderService
from tests.auth_helpers import TEST_AUTH_SECRET, bearer_headers, create_test_user

FAKE_MP4 = b"fake-mp4-bytes"
EXPECTED_NODES = ["start", "ytdlp", "whisper", "openai", "render", "end"]


class FakeDownloader:
    async def download(self, url: str, target_dir: Path) -> Path:
        target_dir.mkdir(parents=True, exist_ok=True)
        output = target_dir / "source.mp4"
        output.write_bytes(FAKE_MP4)
        return output


class FakeTranscriber:
    def __init__(self, error: str | None = None) -> None:
        self._error = error

    async def transcribe(self, media_path: Path, clip_id: str, language: str) -> list[Sentence]:
        if self._error:
            raise ToolError(self._error)
        return [
            Sentence(start=0.0, end=8.0, text="Hola a todos."),
            Sentence(start=8.0, end=20.0, text="Este es el momento clave."),
            Sentence(start=20.0, end=30.0, text="Gracias por ver."),
        ]


class FakePlanner:
    async def plan(
        self,
        sentences: list[Sentence],
        instructions: str,
        max_clips: int,
        duration_sec: float,
        platform: PlatformProfile | None = None,
    ) -> list[ClipSpec]:
        return [ClipSpec(title="Gancho", start=0.0, end=8.0), ClipSpec(title="Clímax", start=8.0, end=20.0)][:max_clips]


class FakeRenderer:
    async def probe_duration(self, path: Path) -> float:
        return 30.0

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
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"clip")
        if on_progress is not None:
            await on_progress(50.0)
            await on_progress(100.0)
        return output


@pytest.fixture
async def session_factory(tmp_path: Path) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'flows.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


def build_runner(
    session_factory: async_sessionmaker[AsyncSession],
    bus: FlowEventBus,
    storage_dir: Path,
    transcriber: FakeTranscriber | None = None,
) -> FlowRunner:
    return FlowRunner(
        session_factory=session_factory,
        bus=bus,
        downloader=FakeDownloader(),
        transcriber=transcriber or FakeTranscriber(),
        planner=FakePlanner(),
        renderer=FakeRenderer(),
        storage_dir=storage_dir,
    )


async def create_pending_run(session_factory: async_sessionmaker[AsyncSession]) -> str:
    async with session_factory() as session:
        run = await FlowRepository().create_run(
            session,
            source_url="https://example.com/video",
            instructions="Saca los mejores momentos",
            max_clips=3,
        )
        return run.id


async def test_runner_completes_all_nodes_and_creates_renders(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    bus = FlowEventBus()
    runner = build_runner(session_factory, bus, tmp_path / "storage")
    run_id = await create_pending_run(session_factory)

    await runner.execute(run_id)

    async with session_factory() as session:
        repo = FlowRepository()
        run = await repo.get_run(session, run_id)
        steps = await repo.list_steps(session, run_id)
    assert run is not None
    assert run.status == "completed"
    assert run.error is None
    assert [s.node_key for s in steps] == EXPECTED_NODES
    assert all(s.status == "done" for s in steps)

    history = bus.history(run_id)
    assert [e["seq"] for e in history] == list(range(1, len(history) + 1))
    render_events = [e for e in history if e["type"] == "render"]
    assert len(render_events) == 2
    assert render_events[0]["render"]["url"].startswith("/api/renders/")
    assert history[-1] == {"seq": history[-1]["seq"], "run_id": run_id, "type": "run", "status": "completed"}
    assert (tmp_path / "storage" / "renders" / run_id / "clip-01.mp4").is_file()


async def test_runner_marks_run_failed_when_a_node_fails(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    bus = FlowEventBus()
    runner = build_runner(
        session_factory,
        bus,
        tmp_path / "storage",
        transcriber=FakeTranscriber(error="whisper-cli no está configurado"),
    )
    run_id = await create_pending_run(session_factory)

    await runner.execute(run_id)

    async with session_factory() as session:
        repo = FlowRepository()
        run = await repo.get_run(session, run_id)
        steps = await repo.list_steps(session, run_id)
    assert run is not None
    assert run.status == "failed"
    assert run.error == "whisper-cli no está configurado"
    whisper = next(s for s in steps if s.node_key == "whisper")
    assert whisper.status == "error"
    assert "openai" not in [s.node_key for s in steps]
    assert bus.is_terminal(bus.history(run_id)[-1])


@pytest.fixture
async def flow_client(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> AsyncGenerator[AsyncClient, None]:
    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=tmp_path / "dist",
        auth_secret_key=TEST_AUTH_SECRET,
    )
    bus = FlowEventBus()
    service = FlowService(runner=build_runner(session_factory, bus, tmp_path / "storage"))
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

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=bearer_headers(user),
    ) as client:
        yield client


async def wait_for_status(client: AsyncClient, run_id: str, expected: set[str]) -> dict[str, Any]:
    for _ in range(200):
        response = await client.get(f"/api/flows/{run_id}")
        payload = response.json()
        if payload["run"]["status"] in expected:
            return payload
        await asyncio.sleep(0.05)
    raise AssertionError("La ejecución no terminó a tiempo")


async def test_post_flow_run_streams_events_and_lists_renders(flow_client: AsyncClient) -> None:
    response = await flow_client.post(
        "/api/flows/run",
        json={"source_url": "https://example.com/video", "instructions": "Dame 2 clips virales", "max_clips": 2},
    )
    assert response.status_code == 202
    run_id = response.json()["id"]

    detail = await wait_for_status(flow_client, run_id, {"completed", "failed"})
    assert detail["run"]["status"] == "completed"
    assert len(detail["steps"]) == len(EXPECTED_NODES)

    stream = await flow_client.get(f"/api/flows/{run_id}/events")
    assert stream.status_code == 200
    assert stream.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    assert events[-1]["type"] == "run"
    assert events[-1]["status"] == "completed"
    assert sum(1 for e in events if e["type"] == "render") == 2

    renders = await flow_client.get("/api/renders")
    assert renders.status_code == 200
    items = renders.json()
    assert len(items) == 2
    file_response = await flow_client.get(items[0]["url"])
    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "video/mp4"


async def test_post_flow_run_rejects_invalid_payload(flow_client: AsyncClient) -> None:
    response = await flow_client.post(
        "/api/flows/run",
        json={"source_url": "no-es-una-url", "instructions": "corto", "max_clips": 9},
    )
    assert response.status_code == 422


async def test_unknown_run_returns_404(flow_client: AsyncClient) -> None:
    response = await flow_client.get("/api/flows/inexistente")
    assert response.status_code == 404
    events = await flow_client.get("/api/flows/inexistente/events")
    assert events.status_code == 404


async def test_post_flow_upload_mp4_completes_run(flow_client: AsyncClient) -> None:
    response = await flow_client.post(
        "/api/flows/run-upload",
        data={"instructions": "Extrae 2 momentos clave del video", "max_clips": "2"},
        files={"video": ("demo.mp4", FAKE_MP4, "video/mp4")},
    )
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert response.json()["source_url"] == "upload://demo.mp4"

    detail = await wait_for_status(flow_client, run_id, {"completed", "failed"})
    assert detail["run"]["status"] == "completed"
    assert len(detail["steps"]) == len(EXPECTED_NODES)


async def test_post_flow_upload_rejects_non_mp4(flow_client: AsyncClient) -> None:
    response = await flow_client.post(
        "/api/flows/run-upload",
        data={"instructions": "Extrae 2 momentos clave del video", "max_clips": "2"},
        files={"video": ("demo.mov", FAKE_MP4, "video/quicktime")},
    )
    assert response.status_code == 422


async def test_delete_render_removes_record_and_files(flow_client: AsyncClient) -> None:
    response = await flow_client.post(
        "/api/flows/run-upload",
        data={"instructions": "Extrae 1 momento clave del video", "max_clips": "1"},
        files={"video": ("demo.mp4", FAKE_MP4, "video/mp4")},
    )
    assert response.status_code == 202
    run_id = response.json()["id"]
    detail = await wait_for_status(flow_client, run_id, {"completed", "failed"})
    assert detail["run"]["status"] == "completed"

    renders = (await flow_client.get("/api/renders")).json()
    assert len(renders) == 1
    render_id = renders[0]["id"]

    deleted = await flow_client.delete(f"/api/renders/{render_id}")
    assert deleted.status_code == 204
    assert (await flow_client.get("/api/renders")).json() == []
    assert (await flow_client.delete(f"/api/renders/{render_id}")).status_code == 404


async def test_post_flow_upload_persists_platform_framing_and_subtitles(flow_client: AsyncClient) -> None:
    response = await flow_client.post(
        "/api/flows/run-upload",
        data={
            "instructions": "Extrae momentos divertidos del curso",
            "max_clips": "2",
            "platform": "tiktok",
            "framing_mode": "center_crop",
            "burn_subtitles": "false",
        },
        files={"video": ("curso.mp4", FAKE_MP4, "video/mp4")},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["platform"] == "tiktok"
    assert body["framing_mode"] == "center_crop"
    assert body["burn_subtitles"] is False

    detail = await wait_for_status(flow_client, body["id"], {"completed", "failed"})
    assert detail["run"]["status"] == "completed"


def test_subtitles_ass_offsets_timestamps_relative_to_clip(tmp_path: Path) -> None:
    sentences = [
        Sentence(start=2.0, end=5.0, text="Fuera de rango"),
        Sentence(start=10.5, end=14.0, text="Primera frase del clip"),
        Sentence(start=14.0, end=19.0, text="Segunda frase"),
    ]
    out = write_clip_subtitles_ass(
        sentences,
        clip_start=10.0,
        clip_end=18.0,
        width=1080,
        height=1920,
        output_path=tmp_path / "clip.ass",
    )
    assert out is not None
    content = out.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    assert "Fuera de rango" not in content
    assert "Dialogue: 0,0:00:00.50,0:00:04.00,Default,,0,0,0,,Primera frase del clip" in content
    assert "Dialogue: 0,0:00:04.00,0:00:08.00,Default,,0,0,0,,Segunda frase" in content


def test_build_video_filter_supports_blur_crop_and_subtitles(tmp_path: Path) -> None:
    sub = tmp_path / "sub.ass"
    sub.write_text("dummy", encoding="utf-8")

    blur_filter, is_complex = build_video_filter(
        width=1080,
        height=1920,
        framing_mode="blur_bg",
        subtitle_path=sub,
    )
    assert is_complex is True
    assert blur_filter is not None
    # El fondo se difumina en miniatura (1/8 de 1080x1920) y luego se escala de vuelta.
    assert "scale=135:240" in blur_filter
    assert "boxblur=3:2" in blur_filter
    assert "scale=1080:1920:flags=bilinear[bg]" in blur_filter
    assert "ass='" in blur_filter

    crop_filter, is_complex_crop = build_video_filter(
        width=1080,
        height=1920,
        framing_mode="center_crop",
        subtitle_path=None,
    )
    assert is_complex_crop is False
    assert crop_filter is not None
    assert "crop=1080:1920" in crop_filter
    assert "ass=" not in crop_filter


def test_parse_progress_seconds_reads_out_time_us_only() -> None:
    assert parse_progress_seconds("out_time_us=1500000") == 1.5
    assert parse_progress_seconds("progress=end") is None
    assert parse_progress_seconds("out_time_us=N/A") is None


async def test_global_channel_receives_every_event_without_history() -> None:
    bus = FlowEventBus()
    queue = bus.subscribe(GLOBAL_CHANNEL)

    bus.publish("run-a", {"type": "progress", "percent": 10.0})

    event = await asyncio.wait_for(queue.get(), timeout=1)
    assert event["run_id"] == "run-a"
    assert bus.history(GLOBAL_CHANNEL) == []
    bus.unsubscribe(GLOBAL_CHANNEL, queue)


class ConcurrencyRenderer(FakeRenderer):
    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    async def cut(
        self,
        source: Path,
        start: float,
        end: float,
        output: Path,
        *,
        on_progress: Callable[[float], Awaitable[None]] | None = None,
        **kwargs: Any,
    ) -> Path:
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.05)
            if on_progress is not None:
                await on_progress(40.0)
            return await super().cut(source, start, end, output, on_progress=on_progress, **kwargs)
        finally:
            self.active -= 1


async def test_runner_renders_clips_in_parallel_and_emits_progress(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    bus = FlowEventBus()
    renderer = ConcurrencyRenderer()
    runner = FlowRunner(
        session_factory=session_factory,
        bus=bus,
        downloader=FakeDownloader(),
        transcriber=FakeTranscriber(),
        planner=FakePlanner(),
        renderer=renderer,
        storage_dir=tmp_path / "storage",
    )
    run_id = await create_pending_run(session_factory)

    await runner.execute(run_id)

    async with session_factory() as session:
        run = await FlowRepository().get_run(session, run_id)
    assert run is not None
    assert run.status == "completed"
    assert renderer.max_active == 2

    history = bus.history(run_id)
    progress = [e for e in history if e["type"] == "progress"]
    assert {e["clip_index"] for e in progress} == {1, 2}
    assert all(e["clip_total"] == 2 and e["node_key"] == "render" for e in progress)
    assert len([e for e in history if e["type"] == "render"]) == 2


class FakeObjectStorage:
    def __init__(self, base_url: str = "https://pub-test.r2.dev") -> None:
        self.base_url = base_url.rstrip("/")
        self.uploaded: dict[str, bytes] = {}
        self.deleted: list[str] = []

    async def upload_file(self, local_path: Path, key: str, content_type: str = "video/mp4") -> str:
        self.uploaded[key] = local_path.read_bytes()
        return f"{self.base_url}/{key}"

    async def delete_object(self, key: str) -> None:
        self.deleted.append(key)
        self.uploaded.pop(key, None)

    async def head_bucket(self) -> bool:
        return True


async def test_runner_uploads_to_object_storage_and_delete_cleans_r2(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    bus = FlowEventBus()
    storage = FakeObjectStorage()
    runner = FlowRunner(
        session_factory=session_factory,
        bus=bus,
        downloader=FakeDownloader(),
        transcriber=FakeTranscriber(),
        planner=FakePlanner(),
        renderer=FakeRenderer(),
        storage_dir=tmp_path / "storage",
        object_storage=storage,
    )
    run_id = await create_pending_run(session_factory)

    await runner.execute(run_id)

    assert len(storage.uploaded) == 2
    assert all(key.startswith(f"renders/{run_id}/clip-") for key in storage.uploaded)
    # El archivo local temporal se limpia tras subir a R2
    assert not (tmp_path / "storage" / "renders" / run_id / "clip-01.mp4").exists()

    render_events = [e for e in bus.history(run_id) if e["type"] == "render"]
    assert len(render_events) == 2
    assert all(e["render"]["url"].startswith("https://pub-test.r2.dev/renders/") for e in render_events)

    render_service = RenderService(object_storage=storage)
    async with session_factory() as session:
        renders = await render_service.list_renders(session)
        assert len(renders) == 2
        first = renders[0]
        assert first.storage_key is not None
        assert first.public_url is not None
        deleted = await render_service.delete_render(session, first.id)
        assert deleted is True
        assert first.storage_key in storage.deleted
