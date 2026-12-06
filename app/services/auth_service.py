"""Login y aprovisionamiento del único usuario del sistema."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools.base import ToolError
from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user_repository import UserRepository


class AuthService:
    def __init__(self, *, settings: Settings) -> None:
        self._settings = settings
        self._users = UserRepository()

    def login_info(self) -> dict[str, str | bool]:
        email = self._settings.provider_contact_email.strip() or "player.b.1996@gmail.com"
        return {
            "registration_open": False,
            "provider_contact_email": email,
            "message": f"No hay registro público. Para obtener un usuario contacta al proveedor: {email}",
        }

    async def login(self, session: AsyncSession, *, username: str, password: str) -> tuple[User, str]:
        user = await self._users.get_by_username(session, username.strip())
        if user is None or not verify_password(password, user.password_hash):
            raise ToolError("Usuario o clave incorrectos")
        if not self._settings.auth_secret_key.strip():
            raise ToolError("Falta AUTH_SECRET_KEY en .env")
        token = create_access_token(
            secret=self._settings.auth_secret_key,
            user_id=user.id,
            username=user.username,
            expire_hours=self._settings.auth_token_expire_hours,
        )
        return user, token

    async def bootstrap_if_needed(self, session: AsyncSession) -> User | None:
        """Crea el único usuario si la tabla está vacía y hay AUTH_BOOTSTRAP_* en .env."""
        count = await self._users.count(session)
        if count > 0:
            result = await session.execute(select(User).order_by(User.id.asc()).limit(1))
            existing = result.scalar_one()
            await self._users.assign_orphan_data(session, existing.id)
            return existing

        username = self._settings.auth_bootstrap_username.strip()
        password = self._settings.auth_bootstrap_password
        if not username or not password:
            return None

        user = await self._users.create(
            session,
            username=username,
            password_hash=hash_password(password),
        )
        await self._users.assign_orphan_data(session, user.id)
        return user
