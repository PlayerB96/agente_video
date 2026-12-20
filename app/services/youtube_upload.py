"""Subida de videos a YouTube (resumable) y miniaturas."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx

from app.agent.tools.base import ToolError

YOUTUBE_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
YOUTUBE_THUMBNAILS_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

ShareFormat = Literal["shorts", "video"]
PrivacyStatus = Literal["private", "unlisted", "public"]


@dataclass(frozen=True, slots=True)
class YouTubeUploadResult:
    video_id: str
    watch_url: str
    privacy_status: str


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def build_chapters_block(segments: list[tuple[str, float]], *, duration_sec: float) -> str:
    """Bloque de minutos clave para la descripción (YouTube key moments)."""
    if duration_sec < 10 or not segments:
        return ""
    lines = ["0:00 Introducción"]
    seen: set[str] = set()
    for title, start in segments:
        stamp = format_timestamp(start)
        if stamp in seen or start <= 0:
            continue
        seen.add(stamp)
        clean = title.strip() or "Sección"
        lines.append(f"{stamp} {clean}")
    if len(lines) < 2:
        return ""
    return "Minutos clave:\n" + "\n".join(lines)


def ensure_shorts_markers(title: str, description: str, *, share_format: ShareFormat) -> tuple[str, str]:
    if share_format != "shorts":
        return title[:100], description
    titled = title.strip()
    if "#shorts" not in titled.lower() and "#Shorts" not in titled:
        titled = f"{titled} #Shorts".strip()
    titled = titled[:100]
    desc = description.strip()
    if "#shorts" not in desc.lower():
        desc = f"{desc}\n\n#Shorts".strip() if desc else "#Shorts"
    return titled, desc


def detect_image_content_type(data: bytes, *, fallback_suffix: str = "") -> str:
    """Detecta MIME de miniatura por magic bytes (no por extensión del archivo temporal)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    suffix = fallback_suffix.lower()
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    return "image/png"


class YouTubeUploader:
    """Cliente de subida a YouTube Data API v3 vía httpx."""

    def __init__(self, *, timeout: float = 600.0) -> None:
        self._timeout = timeout

    async def upload_video(
        self,
        *,
        access_token: str,
        file_path: Path,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: PrivacyStatus,
        category_id: str = "22",
        share_format: ShareFormat = "video",
    ) -> YouTubeUploadResult:
        if not file_path.is_file():
            raise ToolError(f"No se encontró el archivo de video: {file_path}")

        final_title, final_description = ensure_shorts_markers(
            title,
            description,
            share_format=share_format,
        )
        size = file_path.stat().st_size
        metadata: dict[str, Any] = {
            "snippet": {
                "title": final_title[:100],
                "description": final_description[:5000],
                "tags": [tag[:30] for tag in tags if tag.strip()][:15],
                "categoryId": category_id,
            },
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": False,
            },
        }

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(size),
            "X-Upload-Content-Type": "video/mp4",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            init = await client.post(
                YOUTUBE_UPLOAD_URL,
                params={"uploadType": "resumable", "part": "snippet,status"},
                headers=headers,
                content=json.dumps(metadata).encode("utf-8"),
            )
            if init.status_code >= 400:
                raise ToolError(f"YouTube rechazó iniciar la subida: {init.text[:400]}")
            session_uri = init.headers.get("Location") or init.headers.get("location")
            if not session_uri:
                raise ToolError("YouTube no devolvió la URI de subida resumable")

            # AsyncClient no acepta file handles síncronos como `content`.
            put = await client.put(
                session_uri,
                content=file_path.read_bytes(),
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "video/mp4",
                    "Content-Length": str(size),
                },
            )
            if put.status_code >= 400:
                raise ToolError(f"YouTube rechazó el archivo: {put.text[:400]}")
            payload = put.json()
            video_id = str(payload.get("id") or "")
            if not video_id:
                raise ToolError("YouTube no devolvió video_id tras la subida")
            return YouTubeUploadResult(
                video_id=video_id,
                watch_url=f"https://www.youtube.com/watch?v={video_id}",
                privacy_status=privacy_status,
            )

    async def wait_until_processed(
        self,
        *,
        access_token: str,
        video_id: str,
        timeout_sec: float = 240.0,
        poll_sec: float = 4.0,
    ) -> None:
        """Espera a que el video termine de procesarse (necesario para miniatura de Shorts)."""
        deadline = time.monotonic() + timeout_sec
        async with httpx.AsyncClient(timeout=30.0) as client:
            while time.monotonic() < deadline:
                response = await client.get(
                    YOUTUBE_VIDEOS_URL,
                    params={"part": "processingDetails,status", "id": video_id},
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if response.status_code >= 400:
                    raise ToolError(f"No se pudo consultar el estado del video: {response.text[:300]}")
                items = response.json().get("items") or []
                if not items:
                    await asyncio.sleep(poll_sec)
                    continue
                details = items[0].get("processingDetails") or {}
                status = str(details.get("processingStatus") or "")
                if status == "succeeded":
                    return
                if status == "failed":
                    raise ToolError("YouTube marcó el video como fallido al procesar")
                # Sin processingDetails aún, o processing/pending: seguir esperando.
                await asyncio.sleep(poll_sec)
        raise ToolError("YouTube tardó demasiado en procesar el video para aplicar la miniatura")

    async def set_thumbnail(self, *, access_token: str, video_id: str, image_path: Path) -> None:
        if not image_path.is_file():
            return
        data = image_path.read_bytes()
        content_type = detect_image_content_type(data, fallback_suffix=image_path.suffix)
        # La API de miniaturas acepta JPEG/PNG; convertimos WebP si hace falta.
        if content_type == "image/webp":
            try:
                from io import BytesIO

                from PIL import Image

                with Image.open(BytesIO(data)) as img:
                    buf = BytesIO()
                    img.convert("RGB").save(buf, format="PNG", optimize=True)
                    data = buf.getvalue()
                content_type = "image/png"
            except Exception as exc:
                raise ToolError("No se pudo convertir la miniatura WebP a PNG") from exc

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                YOUTUBE_THUMBNAILS_URL,
                params={"videoId": video_id},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": content_type,
                },
                content=data,
            )
        if response.status_code >= 400:
            raise ToolError(f"No se pudo subir la miniatura: {response.text[:300]}")
