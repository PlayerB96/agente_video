from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class HealthRepository:
    """Verifica conectividad básica con la base de datos SQLite."""

    async def check_database(self, session: AsyncSession) -> bool:
        result = await session.execute(text("SELECT 1"))
        return bool(result.scalar_one() == 1)
