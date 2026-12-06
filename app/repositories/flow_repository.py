from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flow import FlowRun, FlowSegment, FlowStep


class FlowRepository:
    """Único punto de acceso a las tablas flow_runs, flow_steps y flow_segments."""

    async def create_run(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        source_url: str,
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
        run = FlowRun(
            user_id=user_id,
            status="pending",
            source_url=source_url,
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
        session.add(run)
        await session.commit()
        await session.refresh(run)
        return run

    async def add_segments(
        self,
        session: AsyncSession,
        run_id: str,
        segments: Sequence[tuple[str, float, float]],
    ) -> None:
        for index, (title, start, end) in enumerate(segments, start=1):
            session.add(FlowSegment(run_id=run_id, order_index=index, title=title, start_sec=start, end_sec=end))
        await session.commit()

    async def list_segments(self, session: AsyncSession, run_id: str) -> list[FlowSegment]:
        result = await session.execute(
            select(FlowSegment).where(FlowSegment.run_id == run_id).order_by(FlowSegment.order_index)
        )
        return list(result.scalars().all())

    async def get_run(self, session: AsyncSession, run_id: str) -> FlowRun | None:
        return await session.get(FlowRun, run_id)

    async def set_run_status(
        self,
        session: AsyncSession,
        run_id: str,
        status: str,
        error: str | None = None,
    ) -> None:
        run = await session.get(FlowRun, run_id)
        if run is None:
            return
        run.status = status
        run.error = error
        await session.commit()

    async def open_step(
        self,
        session: AsyncSession,
        run_id: str,
        node_key: str,
        message: str,
    ) -> int:
        step = FlowStep(run_id=run_id, node_key=node_key, status="running", message=message)
        session.add(step)
        await session.commit()
        await session.refresh(step)
        return step.id

    async def close_step(
        self,
        session: AsyncSession,
        step_id: int,
        status: str,
        message: str,
        duration_ms: int,
    ) -> None:
        step = await session.get(FlowStep, step_id)
        if step is None:
            return
        step.status = status
        step.message = message
        step.duration_ms = duration_ms
        await session.commit()

    async def list_steps(self, session: AsyncSession, run_id: str) -> list[FlowStep]:
        result = await session.execute(select(FlowStep).where(FlowStep.run_id == run_id).order_by(FlowStep.id))
        return list(result.scalars().all())

    async def list_active_runs(self, session: AsyncSession, *, user_id: int | None = None) -> list[FlowRun]:
        stmt = select(FlowRun).where(FlowRun.status.in_(("pending", "running")))
        if user_id is not None:
            stmt = stmt.where(FlowRun.user_id == user_id)
        result = await session.execute(stmt.order_by(FlowRun.created_at.desc()))
        return list(result.scalars().all())

    async def get_run_for_user(self, session: AsyncSession, run_id: str, user_id: int) -> FlowRun | None:
        result = await session.execute(select(FlowRun).where(FlowRun.id == run_id, FlowRun.user_id == user_id))
        return result.scalar_one_or_none()
