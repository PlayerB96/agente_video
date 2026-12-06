"""Acceso a la tabla users."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flow import FlowRun
from app.models.social import SocialAccount
from app.models.user import User


class UserRepository:
    async def count(self, session: AsyncSession) -> int:
        result = await session.execute(select(func.count(User.id)))
        return int(result.scalar_one())

    async def get(self, session: AsyncSession, user_id: int) -> User | None:
        return await session.get(User, user_id)

    async def get_by_username(self, session: AsyncSession, username: str) -> User | None:
        result = await session.execute(select(User).where(User.username == username))
        return result.scalar_one_or_none()

    async def create(self, session: AsyncSession, *, username: str, password_hash: str) -> User:
        user = User(username=username, password_hash=password_hash)
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user

    async def assign_orphan_data(self, session: AsyncSession, user_id: int) -> None:
        """Asocia filas antiguas sin dueño al único usuario aprovisionado."""
        await session.execute(update(FlowRun).where(FlowRun.user_id.is_(None)).values(user_id=user_id))
        await session.execute(update(SocialAccount).where(SocialAccount.user_id.is_(None)).values(user_id=user_id))
        await session.commit()
