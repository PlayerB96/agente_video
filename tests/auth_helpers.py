"""Helpers de autenticación para tests."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.user import User

TEST_AUTH_SECRET = "test-auth-secret-key-for-jwt-signing-only"


async def create_test_user(
    session: AsyncSession,
    *,
    username: str = "admin",
    password: str = "secret123",
) -> User:
    user = User(username=username, password_hash=hash_password(password))
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


def bearer_headers(user: User, *, secret: str = TEST_AUTH_SECRET) -> dict[str, str]:
    token = create_access_token(secret=secret, user_id=user.id, username=user.username, expire_hours=24)
    return {"Authorization": f"Bearer {token}"}
