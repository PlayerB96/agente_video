"""Cliente OAuth 2.0 de Google para vincular canales de YouTube."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from app.agent.tools.base import ToolError

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
YOUTUBE_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"

# upload se pide ya para no re-consentir cuando exista Compartir.
YOUTUBE_SCOPES = (
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
)


@dataclass(frozen=True, slots=True)
class OAuthTokens:
    access_token: str
    refresh_token: str
    expires_at: datetime | None
    scopes: str


@dataclass(frozen=True, slots=True)
class YouTubeChannel:
    channel_id: str
    title: str
    handle: str
    channel_url: str
    avatar_url: str | None


class YouTubeOAuthClient:
    """Intercambia códigos OAuth y consulta el canal del usuario autenticado."""

    def __init__(self, *, client_id: str, client_secret: str, redirect_uri: str) -> None:
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self._redirect_uri = redirect_uri.strip()

    def build_auth_url(self, state: str) -> str:
        params = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": " ".join(YOUTUBE_SCOPES),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    async def exchange_code(self, code: str) -> OAuthTokens:
        data = {
            "code": code,
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "redirect_uri": self._redirect_uri,
            "grant_type": "authorization_code",
        }
        payload = await self._post_form(GOOGLE_TOKEN_URL, data)
        return self._parse_tokens(payload, require_refresh=True)

    async def refresh_access_token(self, refresh_token: str) -> OAuthTokens:
        data = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        payload = await self._post_form(GOOGLE_TOKEN_URL, data)
        tokens = self._parse_tokens(payload, require_refresh=False)
        # Google no siempre reenvía refresh_token en el refresh.
        return OAuthTokens(
            access_token=tokens.access_token,
            refresh_token=refresh_token,
            expires_at=tokens.expires_at,
            scopes=tokens.scopes or " ".join(YOUTUBE_SCOPES),
        )

    async def fetch_channel(self, access_token: str) -> YouTubeChannel:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                YOUTUBE_CHANNELS_URL,
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            raise ToolError(f"YouTube rechazó la consulta del canal: {response.text[:300]}")
        payload = response.json()
        items = payload.get("items") or []
        if not items:
            raise ToolError("La cuenta de Google no tiene un canal de YouTube asociado")
        item = items[0]
        snippet = item.get("snippet") or {}
        custom = str(snippet.get("customUrl") or "").strip()
        handle = custom if custom.startswith("@") else (f"@{custom}" if custom else "")
        channel_id = str(item.get("id") or "")
        thumbs = snippet.get("thumbnails") or {}
        avatar = None
        for key in ("high", "medium", "default"):
            url = (thumbs.get(key) or {}).get("url")
            if url:
                avatar = str(url)
                break
        return YouTubeChannel(
            channel_id=channel_id,
            title=str(snippet.get("title") or "Canal de YouTube"),
            handle=handle,
            channel_url=f"https://www.youtube.com/channel/{channel_id}" if channel_id else "",
            avatar_url=avatar,
        )

    async def revoke_token(self, token: str) -> None:
        async with httpx.AsyncClient(timeout=20.0) as client:
            await client.post(GOOGLE_REVOKE_URL, params={"token": token})

    @staticmethod
    async def _post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, data=data)
        if response.status_code >= 400:
            raise ToolError(f"Google OAuth falló: {response.text[:300]}")
        payload = response.json()
        if not isinstance(payload, dict):
            raise ToolError("Google OAuth devolvió un formato inesperado")
        return payload

    @staticmethod
    def _parse_tokens(payload: dict[str, Any], *, require_refresh: bool) -> OAuthTokens:
        access = str(payload.get("access_token") or "")
        refresh = str(payload.get("refresh_token") or "")
        if not access:
            raise ToolError("Google no devolvió access_token")
        if require_refresh and not refresh:
            raise ToolError(
                "Google no devolvió refresh_token. Revoca el acceso de la app en "
                "https://myaccount.google.com/permissions y vuelve a conectar."
            )
        expires_in = payload.get("expires_in")
        expires_at: datetime | None = None
        if isinstance(expires_in, (int, float)):
            expires_at = datetime.now(UTC) + timedelta(seconds=int(expires_in))
        scopes = str(payload.get("scope") or " ".join(YOUTUBE_SCOPES))
        return OAuthTokens(access_token=access, refresh_token=refresh, expires_at=expires_at, scopes=scopes)
