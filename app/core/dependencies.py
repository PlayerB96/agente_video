from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools.base import ToolError
from app.core.config import Settings, get_settings
from app.core.security import decode_access_token
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.repositories.user_repository import UserRepository

_bearer = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Provee una sesión asíncrona de SQLAlchemy por request."""
    async with AsyncSessionLocal() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


async def get_current_user(
    session: DbSession,
    settings: AppSettings,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    access_token: Annotated[str | None, Query()] = None,
) -> User:
    """Acepta Bearer o ?access_token= (necesario para EventSource/SSE)."""
    raw: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        raw = credentials.credentials
    elif access_token:
        raw = access_token
    if not raw:
        raise HTTPException(status_code=401, detail="Debes iniciar sesión")
    try:
        payload = decode_access_token(token=raw, secret=settings.auth_secret_key)
        user_id = int(str(payload["sub"]))
    except (ToolError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada") from exc

    user = await UserRepository().get(session, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Usuario no encontrado")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
