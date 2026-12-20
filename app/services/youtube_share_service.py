"""Orquesta sugerencias SEO y publicación de renders en YouTube."""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.orchestrator.youtube_seo_planner import YouTubeSeoDraft, YouTubeSeoPlanner
from app.agent.tools.base import ToolError
from app.models.flow import FlowRun, Render
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.repositories.social_repository import SocialRepository
from app.services.r2_storage import ObjectStorage
from app.services.social_service import PROVIDER_YOUTUBE, SocialService
from app.services.youtube_upload import (
    PrivacyStatus,
    ShareFormat,
    YouTubeUploader,
    YouTubeUploadResult,
    build_chapters_block,
    ensure_shorts_markers,
)


def _extract_youtube_video_id(url: str) -> str | None:
    cleaned = url.strip()
    if "youtu.be/" in cleaned:
        return cleaned.rsplit("youtu.be/", 1)[-1].split("?", 1)[0].split("/", 1)[0] or None
    if "shorts/" in cleaned:
        return cleaned.rsplit("shorts/", 1)[-1].split("?", 1)[0].split("/", 1)[0] or None
    if "v=" in cleaned:
        return cleaned.split("v=", 1)[-1].split("&", 1)[0].split("#", 1)[0] or None
    return None


def suggest_share_format(*, platform: str, kind: str, duration_sec: float) -> ShareFormat:
    # YouTube Shorts: vertical/cuadrado y ≤ 3 minutos.
    if duration_sec > 180:
        return "video"
    if platform in {"youtube_shorts", "tiktok", "instagram_reels"}:
        return "shorts"
    if kind == "clip" and duration_sec <= 60:
        return "shorts"
    return "video"


class YouTubeShareService:
    def __init__(
        self,
        *,
        social: SocialService,
        seo_planner: YouTubeSeoPlanner,
        uploader: YouTubeUploader | None = None,
        object_storage: ObjectStorage | None = None,
    ) -> None:
        self._social = social
        self._seo = seo_planner
        self._uploader = uploader or YouTubeUploader()
        self._object_storage = object_storage
        self._renders = RenderRepository()
        self._flows = FlowRepository()
        self._accounts = SocialRepository()

    async def _load_owned_render(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int,
    ) -> tuple[Render, FlowRun]:
        render = await self._renders.get_for_user(session, render_id, user_id)
        if render is None:
            raise ToolError("Render no encontrado")
        run = await self._flows.get_run(session, render.run_id)
        if run is None or run.user_id != user_id:
            raise ToolError("Render no encontrado")
        return render, run

    async def suggest(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int,
        share_format: ShareFormat | None = None,
    ) -> tuple[YouTubeSeoDraft, ShareFormat, float, str, str]:
        render, run = await self._load_owned_render(session, render_id, user_id=user_id)
        duration = max(0.0, float(render.end_sec) - float(render.start_sec))
        fmt = share_format or suggest_share_format(
            platform=run.platform,
            kind=render.kind,
            duration_sec=duration,
        )
        segments = await self._flows.list_segments(session, run.id)
        # Capítulos relativos al video exportado: para long_form usan tiempos de timeline.
        chapter_pairs: list[tuple[str, float]] = []
        for seg in segments:
            rel = float(seg.start_sec)
            if render.kind == "clip":
                rel = max(0.0, float(seg.start_sec) - float(render.start_sec))
            chapter_pairs.append((seg.title, rel))
        chapters = ""
        if fmt == "video":
            chapters = build_chapters_block(chapter_pairs, duration_sec=duration)
        draft = await self._seo.suggest(
            title=render.title,
            instructions=run.instructions,
            share_format=fmt,
            platform=run.platform,
            kind=render.kind,
            duration_sec=duration,
            segment_titles=[s.title for s in segments],
            chapters_block=chapters,
        )
        title, description = ensure_shorts_markers(draft.title, draft.description, share_format=fmt)
        return (
            YouTubeSeoDraft(title=title, description=description, tags=draft.tags),
            fmt,
            duration,
            run.platform,
            run.mode,
        )

    async def share(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int,
        account_id: int,
        share_format: ShareFormat,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: PrivacyStatus,
    ) -> tuple[YouTubeUploadResult, bool, str | None]:
        render, _run = await self._load_owned_render(session, render_id, user_id=user_id)
        account = await self._accounts.get_for_user(session, account_id, user_id)
        if account is None or account.provider != PROVIDER_YOUTUBE:
            raise ToolError("Cuenta de YouTube no encontrada")

        access_token = await self._social.get_valid_access_token(session, account)
        video_path = await self._resolve_video_path(render)

        final_title, final_description = ensure_shorts_markers(title, description, share_format=share_format)
        result = await self._uploader.upload_video(
            access_token=access_token,
            file_path=video_path,
            title=final_title,
            description=final_description,
            tags=tags,
            privacy_status=privacy_status,
            share_format=share_format,
        )

        await self._mark_published(
            session,
            render,
            video_id=result.video_id,
            watch_url=result.watch_url,
        )

        thumb_ok = False
        thumb_error: str | None = None
        thumb_path = await self._resolve_thumbnail_path(render)
        if thumb_path is None:
            thumb_error = "Este render no tiene miniatura generada"
        else:
            try:
                # Shorts: la API solo aplica miniatura custom tras processingStatus=succeeded.
                await self._uploader.wait_until_processed(
                    access_token=access_token,
                    video_id=result.video_id,
                )
                await self._uploader.set_thumbnail(
                    access_token=access_token,
                    video_id=result.video_id,
                    image_path=thumb_path,
                )
                thumb_ok = True
            except ToolError as exc:
                thumb_ok = False
                thumb_error = str(exc)
        return result, thumb_ok, thumb_error

    async def mark_published(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int,
        watch_url: str | None = None,
        video_id: str | None = None,
    ) -> Render:
        """Marca un render como publicado sin volver a subirlo (p. ej. ya está en el canal)."""
        render, _run = await self._load_owned_render(session, render_id, user_id=user_id)
        resolved_id = (video_id or "").strip() or None
        resolved_url = (watch_url or "").strip() or None
        if resolved_url and not resolved_id:
            resolved_id = _extract_youtube_video_id(resolved_url)
        if not resolved_url and resolved_id:
            resolved_url = f"https://www.youtube.com/watch?v={resolved_id}"
        await self._mark_published(
            session,
            render,
            video_id=resolved_id or render.youtube_video_id or "manual",
            watch_url=resolved_url or render.youtube_url,
        )
        return render

    async def _mark_published(
        self,
        session: AsyncSession,
        render: Render,
        *,
        video_id: str,
        watch_url: str | None,
    ) -> None:
        render.youtube_video_id = video_id
        render.youtube_url = watch_url
        render.youtube_published_at = datetime.now(UTC)
        await session.commit()

    async def _resolve_video_path(self, render: Render) -> Path:
        local = Path(render.file_path)
        if local.is_file():
            return local
        if render.public_url and self._object_storage is not None:
            # Descarga temporal desde URL pública (R2).
            tmp = Path(tempfile.mkdtemp(prefix="yt-share-")) / "video.mp4"
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
                response = await client.get(render.public_url)
            if response.status_code >= 400:
                raise ToolError("No se pudo descargar el video desde el almacenamiento remoto")
            tmp.write_bytes(response.content)
            return tmp
        raise ToolError("El archivo del render no está disponible en disco")

    async def _resolve_thumbnail_path(self, render: Render) -> Path | None:
        if render.thumbnail_path:
            path = Path(render.thumbnail_path)
            if path.is_file():
                return path
        if render.thumbnail_url and render.thumbnail_url.startswith("http"):
            async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                response = await client.get(render.thumbnail_url)
            if response.status_code < 400 and response.content:
                raw = response.content
                ext = ".png"
                if raw.startswith(b"\xff\xd8\xff"):
                    ext = ".jpg"
                elif len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                    ext = ".webp"
                tmp = Path(tempfile.mkdtemp(prefix="yt-thumb-")) / f"thumb{ext}"
                tmp.write_bytes(raw)
                return tmp
        return None
