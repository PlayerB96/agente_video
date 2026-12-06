import asyncio
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flow import FlowRun, FlowSegment, FlowStep
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.schemas.flow import ActiveFlowRead, FlowRunCreate
from app.services.flow_runner import FlowRunner

CHUNK_SIZE = 1024 * 1024  # 1 MB
DEFAULT_TARGET_MINUTES = 10


def _long_form_options(
    mode: str,
    target_minutes: int | None,
    transition: str,
) -> tuple[int | None, str]:
    """Normaliza los parámetros de video largo: en modo clips no aplican y se guardan vacíos."""
    if mode != "long_form":
        return None, "cut"
    return target_minutes or DEFAULT_TARGET_MINUTES, transition


class FlowService:
    """Crea ejecuciones y las lanza en segundo plano."""

    def __init__(self, *, runner: FlowRunner) -> None:
        self._runner = runner
        self._flows = FlowRepository()
        self._renders = RenderRepository()
        self._tasks: set[asyncio.Task[None]] = set()

    def _schedule(self, run_id: str) -> None:
        task = asyncio.create_task(self._runner.execute(run_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def create_run(
        self,
        session: AsyncSession,
        payload: FlowRunCreate,
        *,
        user_id: int | None = None,
    ) -> FlowRun:
        target_minutes, transition = _long_form_options(payload.mode, payload.target_minutes, payload.transition)
        run = await self._flows.create_run(
            session,
            user_id=user_id,
            source_url=str(payload.source_url),
            instructions=payload.instructions,
            max_clips=payload.max_clips,
            platform=payload.platform,
            framing_mode=payload.framing_mode,
            burn_subtitles=payload.burn_subtitles,
            apply_brand_config=payload.apply_brand_config,
            mode=payload.mode,
            target_minutes=target_minutes,
            transition=transition,
        )
        self._schedule(run.id)
        return run

    async def create_upload_run(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        video: UploadFile,
        instructions: str,
        max_clips: int,
        platform: str = "youtube_shorts",
        framing_mode: str = "blur_bg",
        burn_subtitles: bool = True,
        apply_brand_config: bool = True,
        mode: str = "clips",
        target_minutes: int | None = None,
        transition: str = "cut",
    ) -> FlowRun:
        safe_name = Path(video.filename or "video.mp4").name
        target_minutes, transition = _long_form_options(mode, target_minutes, transition)
        run = await self._flows.create_run(
            session,
            user_id=user_id,
            source_url=f"upload://{safe_name}",
            instructions=instructions,
            max_clips=max_clips,
            platform=platform,
            framing_mode=framing_mode,
            burn_subtitles=burn_subtitles,
            apply_brand_config=apply_brand_config,
            mode=mode,
            target_minutes=target_minutes,
            transition=transition,
        )
        target_dir = self._runner.storage_dir / "downloads" / run.id
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / "source.mp4"

        with target_path.open("wb") as out:
            while chunk := await video.read(CHUNK_SIZE):
                out.write(chunk)

        self._schedule(run.id)
        return run

    async def get_detail(
        self,
        session: AsyncSession,
        run_id: str,
        *,
        user_id: int | None = None,
    ) -> tuple[FlowRun, list[FlowStep]] | None:
        if user_id is None:
            run = await self._flows.get_run(session, run_id)
        else:
            run = await self._flows.get_run_for_user(session, run_id, user_id)
        if run is None:
            return None
        steps = await self._flows.list_steps(session, run_id)
        return run, steps

    async def get_segments(self, session: AsyncSession, run_id: str) -> list[FlowSegment]:
        return await self._flows.list_segments(session, run_id)

    async def list_active(self, session: AsyncSession, *, user_id: int | None = None) -> list[ActiveFlowRead]:
        runs = await self._flows.list_active_runs(session, user_id=user_id)
        items: list[ActiveFlowRead] = []
        for run in runs:
            steps = await self._flows.list_steps(session, run.id)
            last_step = steps[-1] if steps else None
            rendered = await self._renders.count_by_run(session, run.id)
            items.append(
                ActiveFlowRead(
                    id=run.id,
                    status=run.status,
                    source_url=run.source_url,
                    platform=run.platform,
                    max_clips=run.max_clips,
                    rendered_clips=rendered,
                    current_step=last_step.node_key if last_step else None,
                    current_message=last_step.message if last_step else "Preparando ejecución...",
                    created_at=run.created_at,
                )
            )
        return items
