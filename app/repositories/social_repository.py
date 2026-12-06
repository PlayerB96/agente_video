"""Acceso a la tabla social_accounts."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.social import SocialAccount


class SocialRepository:
    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[SocialAccount]:
        result = await session.execute(
            select(SocialAccount).where(SocialAccount.user_id == user_id).order_by(SocialAccount.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_for_user(self, session: AsyncSession, account_id: int, user_id: int) -> SocialAccount | None:
        result = await session.execute(
            select(SocialAccount).where(SocialAccount.id == account_id, SocialAccount.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_by_provider_external(
        self,
        session: AsyncSession,
        provider: str,
        external_account_id: str,
    ) -> SocialAccount | None:
        result = await session.execute(
            select(SocialAccount).where(
                SocialAccount.provider == provider,
                SocialAccount.external_account_id == external_account_id,
            )
        )
        return result.scalar_one_or_none()

    async def save(self, session: AsyncSession, account: SocialAccount) -> SocialAccount:
        session.add(account)
        await session.commit()
        await session.refresh(account)
        return account

    async def delete(self, session: AsyncSession, account: SocialAccount) -> None:
        await session.delete(account)
        await session.commit()
