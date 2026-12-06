from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import BrandSettings, KeywordRule


class SettingsRepository:
    """Acceso a datos para brand_settings y keyword_rules."""

    async def get_or_create_brand(self, session: AsyncSession) -> BrandSettings:
        brand = await session.get(BrandSettings, 1)
        if brand is None:
            brand = BrandSettings(id=1)
            session.add(brand)
            await session.commit()
            await session.refresh(brand)
        return brand

    async def save_brand(self, session: AsyncSession, brand: BrandSettings) -> BrandSettings:
        session.add(brand)
        await session.commit()
        await session.refresh(brand)
        return brand

    async def list_rules(self, session: AsyncSession, *, only_enabled: bool = False) -> list[KeywordRule]:
        query = select(KeywordRule).order_by(KeywordRule.id.asc())
        if only_enabled:
            query = query.where(KeywordRule.enabled.is_(True))
        result = await session.execute(query)
        return list(result.scalars().all())

    async def get_rule(self, session: AsyncSession, rule_id: int) -> KeywordRule | None:
        return await session.get(KeywordRule, rule_id)

    async def create_rule(self, session: AsyncSession, rule: KeywordRule) -> KeywordRule:
        session.add(rule)
        await session.commit()
        await session.refresh(rule)
        return rule

    async def save_rule(self, session: AsyncSession, rule: KeywordRule) -> KeywordRule:
        session.add(rule)
        await session.commit()
        await session.refresh(rule)
        return rule

    async def delete_rule(self, session: AsyncSession, rule: KeywordRule) -> None:
        await session.delete(rule)
        await session.commit()
