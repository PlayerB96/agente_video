"""Orquesta la vinculación de cuentas sociales (YouTube)."""

import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools.base import ToolError
from app.core.config import Settings
from app.models.social import SocialAccount
from app.repositories.social_repository import SocialRepository
from app.services.token_crypto import TokenCrypto
from app.services.youtube_oauth import YouTubeOAuthClient

PROVIDER_YOUTUBE = "youtube"
STATE_TTL_SEC = 600
TOKEN_REFRESH_SKEW = timedelta(minutes=2)


@dataclass(slots=True)
class _PendingState:
    value: str
    user_id: int
    created_at: float


class SocialService:
    """Lista, conecta y desconecta cuentas de redes. Los states CSRF viven en memoria del proceso."""

    def __init__(self, *, settings: Settings, oauth: YouTubeOAuthClient | None, crypto: TokenCrypto | None) -> None:
        self._settings = settings
        self._oauth = oauth
        self._crypto = crypto
        self._repo = SocialRepository()
        self._pending_states: dict[str, _PendingState] = {}

    def youtube_status(self) -> tuple[bool, str, str | None]:
        configured = self._settings.youtube_oauth_is_configured
        redirect = self._settings.google_redirect_uri.strip()
        if configured:
            return True, redirect, None
        missing: list[str] = []
        if not self._settings.google_client_id.strip():
            missing.append("GOOGLE_CLIENT_ID")
        if not self._settings.google_client_secret.strip():
            missing.append("GOOGLE_CLIENT_SECRET")
        if not self._settings.token_encryption_key.strip():
            missing.append("TOKEN_ENCRYPTION_KEY")
        msg = (
            "Configura en .env: "
            + ", ".join(missing or ["GOOGLE_*"])
            + ". Luego crea un OAuth Client web en Google Cloud con YouTube Data API v3."
        )
        return False, redirect, msg

    async def list_accounts(self, session: AsyncSession, *, user_id: int) -> list[SocialAccount]:
        return await self._repo.list_for_user(session, user_id)

    def start_youtube_connect(self, *, user_id: int) -> str:
        if self._oauth is None or self._crypto is None or not self._settings.youtube_oauth_is_configured:
            raise ToolError("YouTube OAuth no está configurado. Revisa GOOGLE_* y TOKEN_ENCRYPTION_KEY en .env")
        self._purge_expired_states()
        state = secrets.token_urlsafe(32)
        self._pending_states[state] = _PendingState(value=state, user_id=user_id, created_at=time.monotonic())
        return self._oauth.build_auth_url(state)

    async def complete_youtube_callback(self, session: AsyncSession, *, code: str, state: str) -> SocialAccount:
        if self._oauth is None or self._crypto is None:
            raise ToolError("YouTube OAuth no está configurado")
        pending = self._pending_states.pop(state, None)
        if pending is None or time.monotonic() - pending.created_at > STATE_TTL_SEC:
            raise ToolError("El estado OAuth es inválido o expiró. Vuelve a pulsar Conectar YouTube.")

        tokens = await self._oauth.exchange_code(code)
        channel = await self._oauth.fetch_channel(tokens.access_token)

        existing = await self._repo.get_by_provider_external(session, PROVIDER_YOUTUBE, channel.channel_id)
        if existing is None:
            account = SocialAccount(
                user_id=pending.user_id,
                provider=PROVIDER_YOUTUBE,
                external_account_id=channel.channel_id,
                display_name=channel.title,
                handle=channel.handle,
                channel_url=channel.channel_url,
                avatar_url=channel.avatar_url,
                access_token_enc=self._crypto.encrypt(tokens.access_token),
                refresh_token_enc=self._crypto.encrypt(tokens.refresh_token),
                token_expires_at=tokens.expires_at,
                scopes=tokens.scopes,
                status="connected",
            )
        else:
            account = existing
            account.user_id = pending.user_id
            account.display_name = channel.title
            account.handle = channel.handle
            account.channel_url = channel.channel_url
            account.avatar_url = channel.avatar_url
            account.access_token_enc = self._crypto.encrypt(tokens.access_token)
            account.refresh_token_enc = self._crypto.encrypt(tokens.refresh_token)
            account.token_expires_at = tokens.expires_at
            account.scopes = tokens.scopes
            account.status = "connected"

        return await self._repo.save(session, account)

    async def disconnect(self, session: AsyncSession, account_id: int, *, user_id: int) -> bool:
        account = await self._repo.get_for_user(session, account_id, user_id)
        if account is None:
            return False

        if self._oauth is not None and self._crypto is not None:
            try:
                refresh = self._crypto.decrypt(account.refresh_token_enc)
                await self._oauth.revoke_token(refresh)
            except Exception:
                # Si Google no revoca, igual borramos la fila local.
                pass

        await self._repo.delete(session, account)
        return True

    async def get_valid_access_token(self, session: AsyncSession, account: SocialAccount) -> str:
        """Devuelve un access_token usable; refresca y persiste si está por vencer."""
        if self._oauth is None or self._crypto is None:
            raise ToolError("YouTube OAuth no está configurado")
        if account.status == "revoked":
            raise ToolError("La cuenta de YouTube está revocada; vuelve a conectarla en Redes")

        access = self._crypto.decrypt(account.access_token_enc)
        expires_at = account.token_expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        still_valid = expires_at is not None and expires_at > datetime.now(UTC) + TOKEN_REFRESH_SKEW
        if still_valid:
            return access

        refresh = self._crypto.decrypt(account.refresh_token_enc)
        try:
            tokens = await self._oauth.refresh_access_token(refresh)
        except ToolError:
            account.status = "expired"
            await self._repo.save(session, account)
            raise ToolError("El acceso a YouTube expiró; vuelve a conectar la cuenta en Redes") from None

        account.access_token_enc = self._crypto.encrypt(tokens.access_token)
        if tokens.refresh_token:
            account.refresh_token_enc = self._crypto.encrypt(tokens.refresh_token)
        account.token_expires_at = tokens.expires_at
        account.scopes = tokens.scopes or account.scopes
        account.status = "connected"
        await self._repo.save(session, account)
        return tokens.access_token

    def frontend_redirect(self, *, connected: str | None = None, error: str | None = None) -> str:
        base = self._settings.frontend_base_url.strip().rstrip("/") or "http://127.0.0.1:5173"
        if connected:
            return f"{base}/redes?connected={connected}"
        if error:
            return f"{base}/redes?error={quote(error[:180], safe='')}"
        return f"{base}/redes"

    def _purge_expired_states(self) -> None:
        now = time.monotonic()
        expired = [key for key, item in self._pending_states.items() if now - item.created_at > STATE_TTL_SEC]
        for key in expired:
            self._pending_states.pop(key, None)
