"""Servicio de miniaturas Nivel 2: extracción de fotograma, recorte con rembg, composición y guardado."""

import asyncio
import io
import json
import tempfile
from pathlib import Path
from typing import Any, Protocol

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.orchestrator.thumbnail_planner import ThumbnailPlanner
from app.agent.tools.base import ToolError
from app.agent.tools.bg_remover import BackgroundRemover
from app.agent.tools.thumbnail import IllustrationPosition, ThumbnailTemplate, compose_thumbnail
from app.models.flow import Render
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.repositories.settings_repository import SettingsRepository
from app.services.r2_storage import ObjectStorage

ALLOWED_IMAGE_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "application/octet-stream"}


class FrameExtractor(Protocol):
    async def extract_frame(self, source: str | Path, timestamp_sec: float, output: Path) -> Path: ...


class ThumbnailService:
    """Orquesta la generación, reemplazo, borrado y sugerencias de miniaturas asociadas a un Render."""

    def __init__(
        self,
        *,
        storage_dir: Path,
        frame_extractor: FrameExtractor,
        bg_remover: BackgroundRemover,
        planner: ThumbnailPlanner,
        object_storage: ObjectStorage | None = None,
    ) -> None:
        self._storage_dir = storage_dir
        self._extractor = frame_extractor
        self._bg_remover = bg_remover
        self._planner = planner
        self._object_storage = object_storage
        self._renders = RenderRepository()
        self._flows = FlowRepository()
        self._settings = SettingsRepository()

    @staticmethod
    def _open_image_bytes(raw: bytes, label: str) -> Image.Image:
        try:
            img = Image.open(io.BytesIO(raw))
            img.load()
            return img.convert("RGBA")
        except Exception as exc:
            raise ToolError(f"No se pudo leer la imagen ({label}): formato no válido") from exc

    async def generate(
        self,
        session: AsyncSession,
        *,
        render_id: int,
        template: ThumbnailTemplate,
        headline: str,
        timestamp_sec: float = 1.0,
        remove_bg: bool = True,
        show_logo: bool = True,
        illustration_position: IllustrationPosition = "bottom_left",
        illustration_scale_pct: int = 24,
        accent_color: str | None = None,
        subject_bytes: bytes | None = None,
        illustration_bytes: bytes | None = None,
    ) -> Render:
        render = await self._renders.get(session, render_id)
        if render is None:
            raise LookupError("Render no encontrado")

        brand = await self._settings.get_or_create_brand(session)
        subject_img = await self._load_subject_image(render, timestamp_sec, subject_bytes)

        use_cutout = remove_bg and template != "frame_classic"
        if use_cutout:
            subject_img = await self._bg_remover.remove(subject_img)

        illustration_img = self._open_image_bytes(illustration_bytes, "ilustración") if illustration_bytes else None

        logo_path: Path | None = None
        if show_logo and brand.logo_path:
            candidate = Path(brand.logo_path)
            if candidate.is_file():
                logo_path = candidate

        thumbs_dir = self._storage_dir / "thumbnails" / render.run_id
        local_thumb = thumbs_dir / f"render-{render.id}.png"
        effective_accent = (accent_color or "").strip() or (
            "#EF4444" if template == "alert_banner" else brand.accent_color
        )

        await asyncio.to_thread(
            compose_thumbnail,
            subject_image=subject_img,
            output_path=local_thumb,
            headline=headline,
            template=template,
            font_family=brand.font_family,
            primary_color=brand.primary_color,
            accent_color=effective_accent,
            subject_is_cutout=use_cutout,
            illustration_image=illustration_img,
            illustration_position=illustration_position,
            illustration_scale_pct=illustration_scale_pct,
            logo_path=logo_path,
        )

        prev_key = render.thumbnail_storage_key
        storage_key: str | None = None
        public_url: str | None = None
        if self._object_storage is not None:
            # Clave única por versión para evitar caché vieja del navegador/CDN al regenerar.
            version = int(local_thumb.stat().st_mtime_ns // 1_000_000)
            storage_key = f"thumbnails/{render.run_id}/render-{render.id}-{version}.png"
            public_url = await self._object_storage.upload_file(local_thumb, storage_key, content_type="image/png")
            local_thumb.unlink(missing_ok=True)
            if thumbs_dir.is_dir() and not any(thumbs_dir.iterdir()):
                thumbs_dir.rmdir()
            if prev_key and prev_key != storage_key:
                await self._object_storage.delete_object(prev_key)
            render.thumbnail_path = None
        else:
            render.thumbnail_path = str(local_thumb)

        config: dict[str, Any] = {
            "template": template,
            "headline": headline,
            "timestamp_sec": round(max(0.0, timestamp_sec), 2),
            "remove_bg": remove_bg,
            "show_logo": show_logo,
            "illustration_position": illustration_position,
            "illustration_scale_pct": illustration_scale_pct,
            "accent_color": effective_accent,
            "has_custom_subject": subject_bytes is not None,
            "has_illustration": illustration_bytes is not None,
        }
        render.thumbnail_storage_key = storage_key
        render.thumbnail_url = public_url
        render.thumbnail_config = json.dumps(config, ensure_ascii=False)

        await session.commit()
        await session.refresh(render)
        return render

    async def _load_subject_image(
        self,
        render: Render,
        timestamp_sec: float,
        subject_bytes: bytes | None,
    ) -> Image.Image:
        if subject_bytes:
            return self._open_image_bytes(subject_bytes, "sujeto")

        local_video = Path(render.file_path)
        source: str | Path
        if local_video.is_file():
            source = local_video
        elif render.public_url:
            source = render.public_url
        else:
            raise ToolError("El archivo de video del render no está disponible para extraer un fotograma")

        with tempfile.TemporaryDirectory(prefix="thumb-frame-") as tmp:
            frame_path = Path(tmp) / "frame.png"
            await self._extractor.extract_frame(source, timestamp_sec, frame_path)
            with Image.open(frame_path) as img:
                img.load()
                return img.convert("RGBA")

    async def delete_thumbnail(self, session: AsyncSession, render_id: int) -> bool:
        render = await self._renders.get(session, render_id)
        if render is None:
            return False

        if render.thumbnail_storage_key and self._object_storage is not None:
            await self._object_storage.delete_object(render.thumbnail_storage_key)

        if render.thumbnail_path:
            thumb_file = Path(render.thumbnail_path)
            thumb_file.unlink(missing_ok=True)
            if thumb_file.parent.is_dir() and not any(thumb_file.parent.iterdir()):
                thumb_file.parent.rmdir()

        render.thumbnail_path = None
        render.thumbnail_storage_key = None
        render.thumbnail_url = None
        render.thumbnail_config = None
        await session.commit()
        return True

    async def suggest_texts(self, session: AsyncSession, render_id: int) -> list[str]:
        render = await self._renders.get(session, render_id)
        if render is None:
            raise LookupError("Render no encontrado")

        run = await self._flows.get_run(session, render.run_id)
        instructions = run.instructions if run is not None else ""
        segments = await self._flows.list_segments(session, render.run_id)
        segment_titles = [seg.title for seg in segments]
        return await self._planner.suggest(
            title=render.title,
            instructions=instructions,
            segment_titles=segment_titles,
        )
