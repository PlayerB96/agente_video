"""Servicio de miniaturas Nivel 2: extracción de fotograma, recorte con rembg, composición y guardado."""

import asyncio
import contextlib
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
from app.agent.tools.presenter import (
    CODE_SCENE_MIN_SCORE,
    code_crop_starts_clean,
    code_scene_score,
    crop_cutout,
    crop_presenter,
    presenter_sharpness,
    quick_presenter_gaze,
    score_presenter_frame,
)
from app.agent.tools.thumb_brands import detect_tool_brands
from app.agent.tools.thumbnail import (
    IllustrationPosition,
    ThumbnailOrientation,
    ThumbnailTemplate,
    compose_thumbnail,
)
from app.models.flow import Render
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.repositories.settings_repository import SettingsRepository
from app.services.r2_storage import ObjectStorage

ALLOWED_IMAGE_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "application/octet-stream"}
VERTICAL_PLATFORMS = frozenset({"youtube_shorts", "tiktok", "instagram_reels"})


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
        use_frame_bg: bool = False,
        illustration_position: IllustrationPosition = "bottom_left",
        illustration_scale_pct: int = 24,
        accent_color: str | None = None,
        subject_bytes: bytes | None = None,
        illustration_bytes: bytes | None = None,
    ) -> Render:
        render = await self._renders.get(session, render_id)
        if render is None:
            raise LookupError("Render no encontrado")

        run = await self._flows.get_run(session, render.run_id)
        orientation = self._orientation_for(render, platform=run.platform if run else None)

        brand = await self._settings.get_or_create_brand(session)
        background_img: Image.Image | None = None
        presenter_cutout: Image.Image | None = None
        chosen_timestamp = timestamp_sec
        scene_img: Image.Image | None = None

        needs_code_scene = template == "clean_center" or use_frame_bg
        span_frames: list[tuple[float, Image.Image]] | None = None
        if not subject_bytes or needs_code_scene:
            span_frames = await self._load_span_frames(render)

        if subject_bytes:
            subject_img = self._open_image_bytes(subject_bytes, "sujeto")
            if use_frame_bg:
                background_img = await self._extract_frame_image(render, timestamp_sec)
            if remove_bg:
                cutout = await self._safe_cutout(subject_img)
                if cutout is not None:
                    presenter_cutout = crop_cutout(cutout)
            if needs_code_scene:
                scene_img = await self._select_code_scene(render, candidates=span_frames)
        else:
            subject_img, presenter_cutout, chosen_timestamp, scene = await self._select_presenter_shot(
                render,
                preferred_timestamp=timestamp_sec,
                candidates=span_frames,
            )
            if needs_code_scene:
                scene_img = await self._select_code_scene(render, candidates=span_frames) or scene
            if use_frame_bg:
                background_img = scene_img or scene

        tool_brands = detect_tool_brands(
            render.title,
            run.instructions if run is not None else "",
            headline,
            self._clip_transcript_text(render),
        )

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
            subject_is_cutout=False,
            illustration_image=illustration_img,
            illustration_position=illustration_position,
            illustration_scale_pct=illustration_scale_pct,
            logo_path=logo_path,
            orientation=orientation,
            background_image=background_img,
            presenter_cutout=presenter_cutout,
            scene_image=scene_img,
            tool_brands=tool_brands,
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
            "timestamp_sec": round(max(0.0, chosen_timestamp), 2),
            "remove_bg": remove_bg,
            "show_logo": show_logo,
            "use_frame_bg": use_frame_bg,
            "illustration_position": illustration_position,
            "illustration_scale_pct": illustration_scale_pct,
            "accent_color": effective_accent,
            "orientation": orientation,
            "has_custom_subject": subject_bytes is not None,
            "has_illustration": illustration_bytes is not None,
        }
        render.thumbnail_storage_key = storage_key
        render.thumbnail_url = public_url
        render.thumbnail_config = json.dumps(config, ensure_ascii=False)

        await session.commit()
        await session.refresh(render)
        return render

    @staticmethod
    def _opaque_pixel_count(image: Image.Image) -> int:
        alpha = image.convert("RGBA").getchannel("A")
        return sum(alpha.histogram()[32:])

    @classmethod
    def _has_visible_subject(cls, image: Image.Image, *, min_opaque_pixels: int = 800) -> bool:
        """True si el RGBA tiene suficiente área opaca para verse en la miniatura."""
        return cls._opaque_pixel_count(image) >= min_opaque_pixels

    @classmethod
    def _cutout_keeps_enough_content(
        cls,
        original: Image.Image,
        cutout: Image.Image,
        *,
        min_ratio: float = 0.04,
    ) -> bool:
        """Evita quedarnos con un fragmento ínfimo (p. ej. logo casi borrado por rembg)."""
        original_opaque = max(1, cls._opaque_pixel_count(original.convert("RGBA")))
        cutout_opaque = cls._opaque_pixel_count(cutout)
        return (cutout_opaque / original_opaque) >= min_ratio

    @staticmethod
    def _content_aspect(image: Image.Image) -> float:
        rgba = image.convert("RGBA")
        bbox = rgba.getbbox()
        if bbox is None:
            return 1.0
        w = max(1, bbox[2] - bbox[0])
        h = max(1, bbox[3] - bbox[1])
        return w / h

    @classmethod
    def _cutout_preserves_aspect(
        cls,
        original: Image.Image,
        cutout: Image.Image,
        *,
        max_ratio_change: float = 2.2,
    ) -> bool:
        """Rechaza recortes que aplasten/estiren el contenido (típico en logos con rembg)."""
        orig_aspect = cls._content_aspect(original)
        cut_aspect = cls._content_aspect(cutout)
        change = max(orig_aspect / cut_aspect, cut_aspect / orig_aspect)
        return change <= max_ratio_change

    @staticmethod
    def _orientation_for(render: Render, *, platform: str | None) -> ThumbnailOrientation:
        if platform in VERTICAL_PLATFORMS:
            return "portrait"
        if platform == "youtube_landscape" or render.kind == "long_form":
            return "landscape"
        # Fallback: clips cortos sin platform se tratan como vertical.
        if render.kind == "clip" and (render.end_sec - render.start_sec) <= 60 and not platform:
            return "portrait"
        return "landscape"

    async def _safe_cutout(self, image: Image.Image) -> Image.Image | None:
        try:
            cutout = await self._bg_remover.remove(image)
        except Exception:
            return None
        if (
            self._has_visible_subject(cutout)
            and self._cutout_keeps_enough_content(image, cutout)
            and self._cutout_preserves_aspect(image, cutout)
        ):
            return cutout
        return None

    async def _safe_person_cutout(self, image: Image.Image) -> Image.Image | None:
        """Acepta un recorte de persona aunque ocupe poco del fotograma (webcam superpuesta)."""
        try:
            cutout = await self._bg_remover.remove(image)
        except Exception:
            return None
        if self._has_visible_subject(cutout, min_opaque_pixels=600):
            return cutout
        return None

    def _source_video_path(self, render: Render) -> Path | None:
        candidate = self._storage_dir / "downloads" / render.run_id / "source.mp4"
        return candidate if candidate.is_file() else None

    def _sample_timestamps(self, start: float, end: float, *, count: int = 28) -> list[float]:
        span = max(0.4, end - start)
        if span <= 1.2:
            return [start + span / 2]
        inner_start = start + min(0.6, span * 0.08)
        inner_end = end - min(0.6, span * 0.08)
        if count <= 1 or inner_end <= inner_start:
            return [start + span / 2]
        step = (inner_end - inner_start) / (count - 1)
        return [round(inner_start + i * step, 3) for i in range(count)]

    async def _select_presenter_shot(
        self,
        render: Render,
        *,
        preferred_timestamp: float,
        candidates: list[tuple[float, Image.Image]] | None = None,
    ) -> tuple[Image.Image, Image.Image | None, float, Image.Image]:
        """Elige el fotograma más nítido donde aparece la persona y recorta su cara."""
        source = self._source_video_path(render)
        local_render = Path(render.file_path)
        if source is not None:
            video: str | Path = source
            start = max(0.0, float(render.start_sec))
            end = max(start + 0.4, float(render.end_sec))
            timeline = "source"
        elif local_render.is_file() or render.public_url:
            video = local_render if local_render.is_file() else str(render.public_url)
            start = 0.0
            end = max(0.4, float(render.end_sec) - float(render.start_sec))
            timeline = "clip"
        else:
            raise ToolError("El archivo de video del render no está disponible para extraer un fotograma")

        if candidates is None:
            candidates = await self._presenter_candidates(video, start, end)
        # Incluye el instante pedido por si el usuario ya había elegido uno usable.
        preferred = preferred_timestamp if timeline == "clip" else start + preferred_timestamp
        preferred = max(start, min(end, preferred))
        if all(abs(stamp - preferred) > 0.2 for stamp, _frame in candidates):
            with contextlib.suppress(ToolError):
                candidates.append((preferred, await self._extract_from(video, preferred)))

        ranked = sorted(
            ((quick_presenter_gaze(frame), presenter_sharpness(frame), stamp, frame) for stamp, frame in candidates),
            reverse=True,
        )
        if not ranked:
            raise ToolError("No se pudo extraer un fotograma usable del video")

        # El barrido en lote elige candidatos; solo se releen unos pocos instantes exactos.
        shortlist = [stamp for gaze, _sharp, stamp, _frame in ranked if gaze >= 0.45][:4]
        if not shortlist:
            shortlist = [ranked[0][2]]
        rescored: list[tuple[float, float, float, Image.Image]] = []
        for stamp in shortlist:
            try:
                accurate = await self._extract_from(video, stamp)
            except ToolError:
                continue
            rescored.append((quick_presenter_gaze(accurate), presenter_sharpness(accurate), stamp, accurate))
        if rescored:
            ranked = sorted(rescored, reverse=True)

        best_gaze = ranked[0][0]
        chosen_stamp = ranked[0][2]
        chosen_frame = ranked[0][3]
        if best_gaze >= 0.45:
            stamp = chosen_stamp - 0.3
            while stamp <= chosen_stamp + 0.3 + 1e-6:
                rounded = round(stamp, 2)
                stamp += 0.15
                if rounded < start or rounded > end or abs(rounded - chosen_stamp) < 0.04:
                    continue
                try:
                    frame = await self._extract_from(video, rounded)
                except ToolError:
                    continue
                gaze = quick_presenter_gaze(frame)
                sharp = presenter_sharpness(frame)
                if gaze > best_gaze + 0.01 or (
                    abs(gaze - best_gaze) <= 0.01 and sharp > presenter_sharpness(chosen_frame)
                ):
                    best_gaze = gaze
                    chosen_stamp = rounded
                    chosen_frame = frame
        else:
            # Sin cara de frente: cae al puntaje anterior, con menos muestras.
            best_score = -1.0
            for _gaze, _sharp, stamp, frame in ranked[:16]:
                cutout = await self._safe_person_cutout(frame)
                score = score_presenter_frame(frame, cutout)
                if score > best_score:
                    best_score = score
                    chosen_stamp = stamp
                    chosen_frame = frame

        best_cutout = await self._safe_person_cutout(chosen_frame)
        photo = crop_presenter(chosen_frame, best_cutout)
        cut = crop_cutout(best_cutout) if best_cutout is not None else None
        reported = chosen_stamp - start if timeline == "source" else chosen_stamp
        return photo, cut, max(0.0, reported), chosen_frame

    async def _load_span_frames(self, render: Render) -> list[tuple[float, Image.Image]] | None:
        resolved = self._video_source(render)
        if resolved is None:
            return None
        video, start, end, _timeline = resolved
        return await self._presenter_candidates(video, start, end)

    async def _presenter_candidates(
        self,
        video: str | Path,
        start: float,
        end: float,
    ) -> list[tuple[float, Image.Image]]:
        span = getattr(self._extractor, "extract_span_frames", None)
        if callable(span) and isinstance(video, Path):
            with tempfile.TemporaryDirectory(prefix="thumb-span-") as tmp:
                try:
                    extracted = await span(video, start, end, Path(tmp), fps=3.0)
                except ToolError:
                    extracted = []
                loaded: list[tuple[float, Image.Image]] = []
                for stamp, path in extracted:
                    try:
                        with Image.open(path) as img:
                            img.load()
                            loaded.append((float(stamp), img.convert("RGBA")))
                    except OSError:
                        continue
                if loaded:
                    return loaded

        stamps = self._sample_timestamps(start, end, count=36)
        loaded = []
        for stamp in stamps:
            try:
                loaded.append((stamp, await self._extract_from(video, stamp)))
            except ToolError:
                continue
        return loaded

    def _video_source(self, render: Render) -> tuple[str | Path, float, float, str] | None:
        source = self._source_video_path(render)
        local_render = Path(render.file_path)
        if source is not None:
            start = max(0.0, float(render.start_sec))
            end = max(start + 0.4, float(render.end_sec))
            return source, start, end, "source"
        if local_render.is_file() or render.public_url:
            video: str | Path = local_render if local_render.is_file() else str(render.public_url)
            return video, 0.0, max(0.4, float(render.end_sec) - float(render.start_sec)), "clip"
        return None

    async def _select_code_scene(
        self,
        render: Render,
        candidates: list[tuple[float, Image.Image]] | None = None,
    ) -> Image.Image | None:
        resolved = self._video_source(render)
        if resolved is None:
            return None
        video, start, end, _timeline = resolved
        frames = candidates if candidates else await self._presenter_candidates(video, start, end)
        hits: list[tuple[float, float]] = []
        for stamp, frame in frames:
            score = code_scene_score(frame)
            if score >= CODE_SCENE_MIN_SCORE:
                hits.append((score, stamp))
        if not hits:
            return None
        hits.sort(reverse=True)

        probe: list[float] = []
        for _score, hit in hits[:3]:
            stamp = hit - 0.4
            while stamp <= hit + 0.4 + 1e-6:
                rounded = round(stamp, 2)
                if start <= rounded <= end and all(abs(rounded - prev) > 0.05 for prev in probe):
                    probe.append(rounded)
                stamp += 0.2

        best_score = -1.0
        best_frame: Image.Image | None = None
        fallback_score = -1.0
        fallback_frame: Image.Image | None = None
        for stamp in probe:
            try:
                frame = await self._extract_from(video, stamp)
            except ToolError:
                continue
            score = code_scene_score(frame)
            if score < CODE_SCENE_MIN_SCORE:
                continue
            if not code_crop_starts_clean(frame):
                if score > fallback_score:
                    fallback_score = score
                    fallback_frame = frame
                continue
            if score > best_score:
                best_score = score
                best_frame = frame
        if best_frame is not None:
            return best_frame
        return fallback_frame

    def _clip_transcript_text(self, render: Render) -> str:
        source = self._source_video_path(render)
        if source is None:
            return ""
        size = source.stat().st_size
        transcripts = self._storage_dir / "transcripts"
        if not transcripts.is_dir():
            return ""
        start = float(render.start_sec)
        end = float(render.end_sec)
        for path in transcripts.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or data.get("sourceSize") != size:
                continue
            words = data.get("words")
            if not isinstance(words, list):
                return ""
            picked: list[str] = []
            for item in words:
                if not isinstance(item, dict):
                    continue
                stamp = float(item.get("startSec") or 0.0)
                if start - 1.0 <= stamp <= end + 1.0:
                    picked.append(str(item.get("text") or ""))
            return " ".join(picked)
        return ""

    async def _extract_from(self, source: str | Path, timestamp_sec: float) -> Image.Image:
        with tempfile.TemporaryDirectory(prefix="thumb-frame-") as tmp:
            frame_path = Path(tmp) / "frame.png"
            await self._extractor.extract_frame(source, timestamp_sec, frame_path)
            with Image.open(frame_path) as img:
                img.load()
                return img.convert("RGBA")

    async def _extract_frame_image(self, render: Render, timestamp_sec: float) -> Image.Image:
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
