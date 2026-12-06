"""Hash de claves y tokens JWT."""

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.agent.tools.base import ToolError


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(*, secret: str, user_id: int, username: str, expire_hours: int) -> str:
    if not secret.strip():
        raise ToolError("Falta AUTH_SECRET_KEY en .env")
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "username": username,
        "exp": datetime.now(UTC) + timedelta(hours=expire_hours),
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(*, token: str, secret: str) -> dict[str, Any]:
    if not secret.strip():
        raise ToolError("Falta AUTH_SECRET_KEY en .env")
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ToolError("Sesión inválida o expirada") from exc
    if not isinstance(payload, dict) or "sub" not in payload:
        raise ToolError("Token inválido")
    return payload
