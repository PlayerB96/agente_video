"""Ejecuta los nodos del flujo en orden: Inicio -> yt-dlp -> Whisper -> OpenAI -> Render -> Fin."""

import asyncio
import logging
import time
from collections.abc import Awaitable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.tools.base import (
    AudioSfxSpec,
    ClipSpec,
    Downloader,
    ImageOverlaySpec,
    LongFormPlanner,
    Planner,
    Renderer,
    Sentence,
    ToolError,
    Transcriber,
)
from app.agent.tools.presets import FramingMode, PlatformProfile, get_platform_profile
from app.agent.tools.sfx import generate_comment_sfx_wav, generate_subscribe_sfx_wav
from app.agent.tools.subtitles import SubtitleStyle, write_clip_subtitles_ass, write_timeline_subtitles_ass
from app.agent.tools.timeline import (
    DEFAULT_TRANSITION_SEC,
    LongTransition,
    build_timeline,
    validate_transition_fit,
)
from app.agent.tools.triggers import OverlayEvent, match_keyword_rules
from app.agent.tools.youtube_card import render_youtube_subscribe_mov
from app.models.flow import Render
from app.models.settings import BrandSettings, KeywordRule
from app.repositories.flow_repository import FlowRepository
from app.repositories.render_repository import RenderRepository
from app.repositories.settings_repository import SettingsRepository
from app.services.event_bus import FlowEventBus
from app.services.r2_storage import ObjectStorage

logger = logging.getLogger(__name__)
T = TypeVar("T")

# Clips que se renderizan en paralelo. FFmpeg usa un núcleo por proceso (libopenh264), así que
# varios clips a la vez aprovechan la CPU sin saturarla.
RENDER_CONCURRENCY = 3
DEFAULT_LONG_TARGET_MINUTES = 10
LONG_FORM_KIND = "long_form"
CLIP_KIND = "clip"


@dataclass(slots=True)
class _RenderJob:
    """Todo lo que necesita un clip para renderizarse, preparado antes de lanzar FFmpeg."""

    index: int
    clip: ClipSpec
    output: Path
    image_overlays: list[ImageOverlaySpec] = field(default_factory=list)
    audio_sfx: list[AudioSfxSpec] = field(default_factory=list)
    subtitle_path: Path | None = None
    temp_files: list[Path] = field(default_factory=list)

    def cleanup(self) -> None:
        if self.subtitle_path is not None:
            self.subtitle_path.unlink(missing_ok=True)
        for tmp in self.temp_files:
            tmp.unlink(missing_ok=True)


async def _done(message: str) -> tuple[None, str]:
    return None, message


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _coerce_transition(value: str) -> LongTransition:
    if value == "crossfade":
        return "crossfade"
    if value == "fade_black":
        return "fade_black"
    return "cut"


class FlowRunner:
    """Orquesta una ejecución completa, persiste cada nodo y emite eventos en tiempo real."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        bus: FlowEventBus,
        downloader: Downloader,
        transcriber: Transcriber,
        planner: Planner,
        renderer: Renderer,
        storage_dir: Path,
        transcription_language: str = "auto",
        ffmpeg_bin: str = "ffmpeg",
        object_storage: ObjectStorage | None = None,
        long_planner: LongFormPlanner | None = None,
    ) -> None:
        self._sessions = session_factory
        self._bus = bus
        self._downloader = downloader
        self._transcriber = transcriber
        self._planner = planner
        self._long_planner = long_planner
        self._renderer = renderer
        self._storage_dir = storage_dir
        self._language = transcription_language
        self._ffmpeg_bin = ffmpeg_bin
        self._object_storage = object_storage
        self._flows = FlowRepository()
        self._renders = RenderRepository()
        self._settings_repo = SettingsRepository()

    async def execute(self, run_id: str) -> None:
        async with self._sessions() as session:
            run = await self._flows.get_run(session, run_id)
            if run is None:
                logger.error("Ejecución %s no encontrada", run_id)
                return
            source_url = run.source_url
            instructions = run.instructions
            max_clips = run.max_clips
            profile = get_platform_profile(run.platform)
            framing_mode: FramingMode = "center_crop" if run.framing_mode == "center_crop" else "blur_bg"
            burn_subtitles = bool(run.burn_subtitles)
            apply_brand_config = bool(run.apply_brand_config)
            is_long = run.mode == "long_form"
            target_minutes = run.target_minutes or DEFAULT_LONG_TARGET_MINUTES
            transition = _coerce_transition(run.transition)
            brand: BrandSettings | None = None
            rules: list[KeywordRule] = []
            if apply_brand_config:
                brand = await self._settings_repo.get_or_create_brand(session)
                rules = await self._settings_repo.list_rules(session, only_enabled=True)

        await self._set_status(run_id, "running")
        self._bus.publish(run_id, {"type": "run", "status": "running"})

        downloads_dir = self._storage_dir / "downloads" / run_id
        renders_dir = self._storage_dir / "renders" / run_id

        try:
            await self._step(run_id, "start", "Validando parámetros del flujo", _done(f"Entrada: {source_url}"))
            local_source = downloads_dir / "source.mp4"
            if local_source.is_file():
                source = await self._step(
                    run_id,
                    "ytdlp",
                    "Verificando video .mp4 cargado...",
                    self._use_local(local_source),
                )
            else:
                source = await self._step(
                    run_id,
                    "ytdlp",
                    "Descargando fuente permitida con yt-dlp...",
                    self._download(source_url, downloads_dir),
                )
            sentences = await self._step(
                run_id,
                "whisper",
                "Transcribiendo audio con whisper.cpp vía MakeMyClip...",
                self._transcribe(source, run_id),
            )
            if is_long:
                await self._run_long_form(
                    run_id,
                    source,
                    sentences,
                    instructions,
                    target_minutes,
                    transition,
                    renders_dir,
                    burn_subtitles,
                    brand,
                    rules,
                )
            else:
                clips = await self._step(
                    run_id,
                    "openai",
                    f"Planificando cortes para {profile.label} ({profile.aspect_ratio})...",
                    self._plan(source, sentences, instructions, max_clips, profile),
                )
                await self._step(
                    run_id,
                    "render",
                    f"Renderizando clips {profile.width}x{profile.height} con FFmpeg...",
                    self._render(
                        run_id,
                        source,
                        sentences,
                        clips,
                        renders_dir,
                        profile,
                        framing_mode,
                        burn_subtitles,
                        brand,
                        rules,
                    ),
                )
            await self._step(run_id, "end", "Registrando resultado final", _done("Flujo finalizado"))
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            logger.exception("Falló la ejecución %s", run_id)
            await self._set_status(run_id, "failed", error=message)
            self._bus.publish(run_id, {"type": "run", "status": "failed", "error": message})
            return

        await self._set_status(run_id, "completed")
        self._bus.publish(run_id, {"type": "run", "status": "completed"})

    async def _download(self, url: str, target_dir: Path) -> tuple[Path, str]:
        path = await self._downloader.download(url, target_dir)
        return path, f"Video guardado en {path.name}"

    async def _use_local(self, path: Path) -> tuple[Path, str]:
        return path, f"Video local listo: {path.name}"

    @property
    def storage_dir(self) -> Path:
        return self._storage_dir

    async def _transcribe(self, source: Path, run_id: str) -> tuple[list[Sentence], str]:
        sentences = await self._transcriber.transcribe(
            source,
            clip_id=f"src-{run_id[:8]}",
            language=self._language,
        )
        return sentences, f"{len(sentences)} oraciones transcritas"

    async def _plan(
        self,
        source: Path,
        sentences: list[Sentence],
        instructions: str,
        max_clips: int,
        profile: PlatformProfile,
    ) -> tuple[list[ClipSpec], str]:
        duration = await self._renderer.probe_duration(source)
        clips = await self._planner.plan(sentences, instructions, max_clips, duration, platform=profile)
        return clips, f"{len(clips)} clips planificados ({profile.label})"

    async def _run_long_form(
        self,
        run_id: str,
        source: Path,
        sentences: list[Sentence],
        instructions: str,
        target_minutes: int,
        transition: LongTransition,
        renders_dir: Path,
        burn_subtitles: bool,
        brand: BrandSettings | None,
        rules: list[KeywordRule],
    ) -> None:
        segments = await self._step(
            run_id,
            "openai",
            f"Planificando video largo de {target_minutes} min con OpenAI...",
            self._plan_long(run_id, source, sentences, instructions, target_minutes),
        )
        await self._step(
            run_id,
            "render",
            f"Uniendo {len(segments)} segmentos en un solo video con FFmpeg...",
            self._render_long(
                run_id,
                source,
                sentences,
                segments,
                renders_dir,
                transition,
                burn_subtitles,
                brand,
                rules,
            ),
        )

    async def _plan_long(
        self,
        run_id: str,
        source: Path,
        sentences: list[Sentence],
        instructions: str,
        target_minutes: int,
    ) -> tuple[list[ClipSpec], str]:
        if self._long_planner is None:
            raise ToolError("El planificador de video largo no está configurado")
        duration = await self._renderer.probe_duration(source)
        segments = await self._long_planner.plan(sentences, instructions, target_minutes * 60.0, duration)
        async with self._sessions() as session:
            await self._flows.add_segments(session, run_id, [(s.title, s.start, s.end) for s in segments])
        total_min = sum(s.end - s.start for s in segments) / 60
        return segments, f"{len(segments)} segmentos planificados ({total_min:.1f} min de {target_minutes})"

    async def _render_long(
        self,
        run_id: str,
        source: Path,
        sentences: list[Sentence],
        segments: list[ClipSpec],
        renders_dir: Path,
        transition: LongTransition,
        burn_subtitles: bool,
        brand: BrandSettings | None,
        rules: list[KeywordRule],
    ) -> tuple[int, str]:
        segment_specs = [(seg.title, seg.start, seg.end) for seg in segments]
        validate_transition_fit(segment_specs, DEFAULT_TRANSITION_SEC)
        timeline, total_sec = build_timeline(segment_specs, transition, DEFAULT_TRANSITION_SEC)
        width, height = await self._renderer.probe_size(source)
        is_vertical = height > width
        logo_path = self._logo_path(brand)

        image_overlays: list[ImageOverlaySpec] = []
        if brand is not None and brand.logo_always_visible and logo_path is not None:
            # El logo fijo cubre todo el video editado, no se repite por segmento.
            image_overlays.append(
                ImageOverlaySpec(
                    path=logo_path,
                    position=brand.logo_position,
                    scale_pct=brand.logo_scale_pct,
                    opacity=brand.logo_opacity,
                )
            )

        audio_sfx: list[AudioSfxSpec] = []
        temp_files: list[Path] = []
        banner_events: list[OverlayEvent] = []
        if brand is not None and rules:
            for index, seg in enumerate(timeline, start=1):
                triggered = match_keyword_rules(
                    sentences,
                    list(rules),
                    clip_start=seg.source_start,
                    clip_end=seg.source_end,
                    logo_path=logo_path,
                )
                # Los eventos se desplazan a la línea de tiempo editada para que overlays, sfx y banners coincidan.
                shifted = [
                    replace(
                        ev,
                        start_rel=seg.timeline_start + ev.start_rel,
                        end_rel=seg.timeline_start + ev.end_rel,
                    )
                    for ev in triggered
                ]
                overlays, sfx, tmp = await self._event_assets(
                    shifted,
                    prefix=f"long-{index:03d}",
                    renders_dir=renders_dir,
                    brand=brand,
                    logo_path=logo_path,
                    is_vertical=is_vertical,
                )
                image_overlays.extend(overlays)
                audio_sfx.extend(sfx)
                temp_files.extend(tmp)
                banner_events.extend(ev for ev in shifted if ev.action_type == "cta_banner" and ev.display_text)

        subtitle_path: Path | None = None
        if burn_subtitles or banner_events:
            subtitle_path = write_timeline_subtitles_ass(
                sentences,
                timeline=timeline,
                width=width,
                height=height,
                output_path=renders_dir / "long-form.ass",
                style=self._subtitle_style(brand),
                include_speech=burn_subtitles,
                banner_events=banner_events,
            )

        output = renders_dir / "long-form.mp4"
        chapters = [(seg.title, seg.timeline_start, seg.timeline_end) for seg in timeline]

        async def on_progress(percent: float) -> None:
            self._bus.publish(
                run_id,
                {"type": "progress", "node_key": "render", "clip_index": 1, "clip_total": 1, "percent": percent},
            )

        try:
            await self._renderer.concat_segments(
                source,
                output,
                timeline=timeline,
                transition=transition,
                transition_sec=DEFAULT_TRANSITION_SEC,
                subtitle_path=subtitle_path,
                image_overlays=image_overlays or None,
                audio_sfx=audio_sfx or None,
                chapters=chapters,
                on_progress=on_progress,
            )
        finally:
            if subtitle_path is not None:
                subtitle_path.unlink(missing_ok=True)
            for leftover in temp_files:
                leftover.unlink(missing_ok=True)

        await self._persist_output(
            run_id,
            output,
            title=f"Video largo · {len(timeline)} segmentos",
            start_sec=0.0,
            end_sec=total_sec,
            kind=LONG_FORM_KIND,
        )
        return 1, f"Video largo renderizado: {total_sec / 60:.1f} min ({len(timeline)} segmentos)"

    async def _render(
        self,
        run_id: str,
        source: Path,
        sentences: list[Sentence],
        clips: list[ClipSpec],
        renders_dir: Path,
        profile: PlatformProfile,
        framing_mode: FramingMode,
        burn_subtitles: bool,
        brand: BrandSettings | None,
        rules: list[KeywordRule],
    ) -> tuple[int, str]:
        style = self._subtitle_style(brand)
        logo_path = self._logo_path(brand)
        is_vertical = profile.height > profile.width

        jobs: list[_RenderJob] = []
        for index, clip in enumerate(clips, start=1):
            output = renders_dir / f"clip-{index:02d}.mp4"
            triggered: list[OverlayEvent] = (
                match_keyword_rules(
                    sentences,
                    list(rules),
                    clip_start=clip.start,
                    clip_end=clip.end,
                    logo_path=logo_path,
                )
                if brand is not None and rules
                else []
            )
            banner_events = [ev for ev in triggered if ev.action_type == "cta_banner" and ev.display_text]

            image_overlays: list[ImageOverlaySpec] = []
            if brand is not None and brand.logo_always_visible and logo_path is not None:
                image_overlays.append(
                    ImageOverlaySpec(
                        path=logo_path,
                        position=brand.logo_position,
                        scale_pct=brand.logo_scale_pct,
                        opacity=brand.logo_opacity,
                    )
                )
            event_overlays, audio_sfx, temp_files = await self._event_assets(
                triggered,
                prefix=f"clip-{index:02d}",
                renders_dir=renders_dir,
                brand=brand,
                logo_path=logo_path,
                is_vertical=is_vertical,
            )
            image_overlays.extend(event_overlays)

            subtitle_path: Path | None = None
            if burn_subtitles or banner_events:
                subtitle_path = write_clip_subtitles_ass(
                    sentences,
                    clip_start=clip.start,
                    clip_end=clip.end,
                    width=profile.width,
                    height=profile.height,
                    output_path=renders_dir / f"clip-{index:02d}.ass",
                    style=style,
                    include_speech=burn_subtitles,
                    banner_events=banner_events,
                )
            jobs.append(
                _RenderJob(
                    index=index,
                    clip=clip,
                    output=output,
                    image_overlays=image_overlays,
                    audio_sfx=audio_sfx,
                    subtitle_path=subtitle_path,
                    temp_files=temp_files,
                )
            )

        total = len(jobs)
        semaphore = asyncio.Semaphore(RENDER_CONCURRENCY)
        tasks = [
            asyncio.create_task(
                self._render_job(run_id, job, source, total, profile, framing_mode, semaphore),
            )
            for job in jobs
        ]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            for job in jobs:
                job.cleanup()
            raise
        return total, f"{total} clips renderizados ({profile.width}x{profile.height})"

    async def _event_assets(
        self,
        triggered: list[OverlayEvent],
        *,
        prefix: str,
        renders_dir: Path,
        brand: BrandSettings | None,
        logo_path: Path | None,
        is_vertical: bool,
    ) -> tuple[list[ImageOverlaySpec], list[AudioSfxSpec], list[Path]]:
        """Convierte las palabras clave disparadas en overlays, efectos de sonido y archivos temporales."""
        image_overlays: list[ImageOverlaySpec] = []
        audio_sfx: list[AudioSfxSpec] = []
        temp_files: list[Path] = []
        for ev_idx, ev in enumerate(triggered, start=1):
            if ev.action_type == "youtube_subscribe" and brand is not None:
                card_path = renders_dir / f"{prefix}-yt-{ev_idx}.mov"
                card_duration = max(1.5, ev.end_rel - ev.start_rel)
                await render_youtube_subscribe_mov(
                    ffmpeg_bin=self._ffmpeg_bin,
                    output_path=card_path,
                    channel_name=brand.channel_name,
                    channel_handle=brand.channel_handle,
                    logo_path=logo_path,
                    font_family=brand.font_family,
                    primary_color=brand.primary_color,
                    duration_sec=card_duration,
                )
                temp_files.append(card_path)
                sfx_path = renders_dir / f"{prefix}-sfx-yt-{ev_idx}.wav"
                generate_subscribe_sfx_wav(sfx_path, duration_sec=card_duration)
                temp_files.append(sfx_path)
                audio_sfx.append(AudioSfxSpec(path=sfx_path, start_sec=ev.start_rel, volume=0.55))
                image_overlays.append(
                    ImageOverlaySpec(
                        path=card_path,
                        position=ev.position,
                        scale_pct=78 if is_vertical else 44,
                        opacity=1.0,
                        start_sec=ev.start_rel,
                        end_sec=ev.end_rel,
                        animation=ev.animation,
                        is_video=True,
                    )
                )
                continue

            if ev.action_type == "cta_banner":
                sfx_path = renders_dir / f"{prefix}-sfx-cta-{ev_idx}.wav"
                generate_comment_sfx_wav(sfx_path)
                temp_files.append(sfx_path)
                audio_sfx.append(AudioSfxSpec(path=sfx_path, start_sec=ev.start_rel, volume=0.50))

            if ev.asset_path is None:
                continue
            if ev.action_type in ("image_overlay", "logo_pop") or (
                ev.action_type == "cta_banner" and not (brand and brand.logo_always_visible)
            ):
                image_overlays.append(
                    ImageOverlaySpec(
                        path=ev.asset_path,
                        position=ev.position if ev.action_type != "cta_banner" else "top",
                        scale_pct=22 if ev.action_type != "cta_banner" else 16,
                        opacity=1.0,
                        start_sec=ev.start_rel,
                        end_sec=ev.end_rel,
                        animation=ev.animation,
                    )
                )
        return image_overlays, audio_sfx, temp_files

    @staticmethod
    def _subtitle_style(brand: BrandSettings | None) -> SubtitleStyle:
        if brand is None:
            return SubtitleStyle()
        return SubtitleStyle(
            font_family=brand.font_family,
            font_size_vertical=brand.font_size_vertical,
            font_size_horizontal=brand.font_size_horizontal,
            text_color=brand.text_color,
            outline_color=brand.outline_color,
            primary_color=brand.primary_color,
            accent_color=brand.accent_color,
            banner_bg_color=brand.banner_bg_color,
        )

    @staticmethod
    def _logo_path(brand: BrandSettings | None) -> Path | None:
        if brand is None or not brand.logo_path:
            return None
        logo_path = Path(brand.logo_path)
        return logo_path if logo_path.is_file() else None

    async def _render_job(
        self,
        run_id: str,
        job: _RenderJob,
        source: Path,
        total: int,
        profile: PlatformProfile,
        framing_mode: FramingMode,
        semaphore: asyncio.Semaphore,
    ) -> None:
        async def on_progress(percent: float) -> None:
            self._bus.publish(
                run_id,
                {
                    "type": "progress",
                    "node_key": "render",
                    "clip_index": job.index,
                    "clip_total": total,
                    "percent": percent,
                },
            )

        try:
            async with semaphore:
                await self._renderer.cut(
                    source,
                    job.clip.start,
                    job.clip.end,
                    job.output,
                    width=profile.width,
                    height=profile.height,
                    framing_mode=framing_mode,
                    subtitle_path=job.subtitle_path,
                    image_overlays=job.image_overlays or None,
                    audio_sfx=job.audio_sfx or None,
                    on_progress=on_progress,
                )
        finally:
            job.cleanup()

        await self._persist_output(
            run_id,
            job.output,
            title=job.clip.title,
            start_sec=job.clip.start,
            end_sec=job.clip.end,
            kind=CLIP_KIND,
        )

    async def _persist_output(
        self,
        run_id: str,
        output: Path,
        *,
        title: str,
        start_sec: float,
        end_sec: float,
        kind: str,
    ) -> None:
        """Sube el archivo a R2 si está configurado, registra el render y avisa al bus."""
        size_bytes = output.stat().st_size
        storage_key: str | None = None
        public_url: str | None = None
        if self._object_storage is not None:
            storage_key = f"renders/{run_id}/{output.name}"
            public_url = await self._object_storage.upload_file(output, storage_key, content_type="video/mp4")
            output.unlink(missing_ok=True)
            if output.parent.is_dir() and not any(output.parent.iterdir()):
                output.parent.rmdir()

        async with self._sessions() as session:
            render = await self._renders.create(
                session,
                Render(
                    run_id=run_id,
                    title=title,
                    file_path=str(output),
                    storage_key=storage_key,
                    public_url=public_url,
                    start_sec=start_sec,
                    end_sec=end_sec,
                    size_bytes=size_bytes,
                    kind=kind,
                ),
            )
        self._bus.publish(run_id, {"type": "render", "render": self._render_payload(render)})

    @staticmethod
    def _render_payload(render: Render) -> dict[str, Any]:
        return {
            "id": render.id,
            "run_id": render.run_id,
            "title": render.title,
            "start_sec": render.start_sec,
            "end_sec": render.end_sec,
            "size_bytes": render.size_bytes,
            "kind": render.kind,
            "url": render.public_url or f"/api/renders/{render.id}/file?v={render.run_id}",
        }

    async def _step(self, run_id: str, node_key: str, start_message: str, work: Awaitable[tuple[T, str]]) -> T:
        async with self._sessions() as session:
            step_id = await self._flows.open_step(session, run_id, node_key, start_message)
        self._bus.publish(
            run_id,
            {"type": "step", "node_key": node_key, "status": "running", "message": start_message},
        )

        started = time.perf_counter()
        try:
            result, done_message = await work
        except Exception as exc:
            elapsed = _elapsed_ms(started)
            message = str(exc) or exc.__class__.__name__
            await self._close_step(step_id, "error", message, elapsed)
            self._bus.publish(
                run_id,
                {"type": "step", "node_key": node_key, "status": "error", "message": message, "duration_ms": elapsed},
            )
            raise

        elapsed = _elapsed_ms(started)
        await self._close_step(step_id, "done", done_message, elapsed)
        self._bus.publish(
            run_id,
            {"type": "step", "node_key": node_key, "status": "done", "message": done_message, "duration_ms": elapsed},
        )
        return result

    async def _close_step(self, step_id: int, status: str, message: str, duration_ms: int) -> None:
        async with self._sessions() as session:
            await self._flows.close_step(session, step_id, status, message, duration_ms)

    async def _set_status(self, run_id: str, status: str, error: str | None = None) -> None:
        async with self._sessions() as session:
            await self._flows.set_run_status(session, run_id, status, error)
