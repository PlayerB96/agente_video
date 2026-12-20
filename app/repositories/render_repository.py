from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flow import FlowRun, Render


@dataclass(frozen=True, slots=True)
class RenderWithMeta:
    render: Render
    platform: str
    mode: str


class RenderRepository:
    """Único punto de acceso a la tabla renders."""

    async def create(self, session: AsyncSession, render: Render) -> Render:
        session.add(render)
        await session.commit()
        await session.refresh(render)
        return render

    async def get(self, session: AsyncSession, render_id: int) -> Render | None:
        return await session.get(Render, render_id)

    async def get_for_user(self, session: AsyncSession, render_id: int, user_id: int) -> Render | None:
        result = await session.execute(
            select(Render)
            .join(FlowRun, FlowRun.id == Render.run_id)
            .where(Render.id == render_id, FlowRun.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_with_meta_for_user(
        self,
        session: AsyncSession,
        render_id: int,
        user_id: int,
    ) -> RenderWithMeta | None:
        result = await session.execute(
            select(Render, FlowRun.platform, FlowRun.mode)
            .join(FlowRun, FlowRun.id == Render.run_id)
            .where(Render.id == render_id, FlowRun.user_id == user_id)
        )
        row = result.one_or_none()
        if row is None:
            return None
        render, platform, mode = row
        return RenderWithMeta(render=render, platform=str(platform), mode=str(mode))

    async def list_all(self, session: AsyncSession) -> list[Render]:
        result = await session.execute(select(Render).order_by(Render.id.desc()))
        return list(result.scalars().all())

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[Render]:
        result = await session.execute(
            select(Render)
            .join(FlowRun, FlowRun.id == Render.run_id)
            .where(FlowRun.user_id == user_id)
            .order_by(Render.id.desc())
        )
        return list(result.scalars().all())

    async def list_with_meta_for_user(self, session: AsyncSession, user_id: int) -> list[RenderWithMeta]:
        result = await session.execute(
            select(Render, FlowRun.platform, FlowRun.mode)
            .join(FlowRun, FlowRun.id == Render.run_id)
            .where(FlowRun.user_id == user_id)
            .order_by(Render.id.desc())
        )
        return [
            RenderWithMeta(render=render, platform=str(platform), mode=str(mode))
            for render, platform, mode in result.all()
        ]

    async def delete(self, session: AsyncSession, render: Render) -> None:
        await session.delete(render)
        await session.commit()

    async def count_by_run(self, session: AsyncSession, run_id: str) -> int:
        result = await session.execute(select(func.count(Render.id)).where(Render.run_id == run_id))
        return int(result.scalar_one())
