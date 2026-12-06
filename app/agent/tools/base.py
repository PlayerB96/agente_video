"""Contratos de los motores del flujo. Cada nodo del lienzo usa uno de estos puertos."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.agent.tools.presets import FramingMode, PlatformProfile
from app.agent.tools.timeline import LongTransition, TimelineSegment

# Recibe el porcentaje (0-100) del clip que se está renderizando.
RenderProgress = Callable[[float], Awaitable[None]]


class ToolError(Exception):
    """Error controlado de un motor; el mensaje se muestra tal cual en el flujo."""


@dataclass(frozen=True, slots=True)
class Sentence:
    """Oración transcrita con su tiempo en segundos dentro del video."""

    start: float
    end: float
    text: str


@dataclass(frozen=True, slots=True)
class ClipSpec:
    """Clip propuesto por el agente, alineado a los límites de oración."""

    title: str
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class ImageOverlaySpec:
    """Imagen o animación con canal alfa superpuesta sobre el clip en FFmpeg."""

    path: Path
    position: str  # top_left, top_right, bottom_left, bottom_right, top, center, bottom
    scale_pct: int = 16
    opacity: float = 1.0
    start_sec: float | None = None
    end_sec: float | None = None
    animation: str = "fade"
    is_video: bool = False


@dataclass(frozen=True, slots=True)
class AudioSfxSpec:
    """Efecto de sonido WAV mezclado sobre el audio del clip en un instante específico."""

    path: Path
    start_sec: float
    volume: float = 0.55


class Downloader(Protocol):
    async def download(self, url: str, target_dir: Path) -> Path: ...


class Transcriber(Protocol):
    async def transcribe(self, media_path: Path, clip_id: str, language: str) -> list[Sentence]: ...


class Planner(Protocol):
    async def plan(
        self,
        sentences: list[Sentence],
        instructions: str,
        max_clips: int,
        duration_sec: float,
        platform: PlatformProfile | None = None,
    ) -> list[ClipSpec]: ...


class LongFormPlanner(Protocol):
    async def plan(
        self,
        sentences: list[Sentence],
        instructions: str,
        target_sec: float,
        duration_sec: float,
    ) -> list[ClipSpec]: ...


class Renderer(Protocol):
    async def probe_duration(self, path: Path) -> float: ...

    async def probe_size(self, path: Path) -> tuple[int, int]: ...

    async def cut(
        self,
        source: Path,
        start: float,
        end: float,
        output: Path,
        *,
        width: int | None = None,
        height: int | None = None,
        framing_mode: FramingMode = "blur_bg",
        subtitle_path: Path | None = None,
        image_overlays: list[ImageOverlaySpec] | None = None,
        audio_sfx: list[AudioSfxSpec] | None = None,
        on_progress: RenderProgress | None = None,
    ) -> Path: ...

    async def concat_segments(
        self,
        source: Path,
        output: Path,
        *,
        timeline: list[TimelineSegment],
        transition: LongTransition,
        transition_sec: float,
        subtitle_path: Path | None = None,
        image_overlays: list[ImageOverlaySpec] | None = None,
        audio_sfx: list[AudioSfxSpec] | None = None,
        chapters: list[tuple[str, float, float]] | None = None,
        on_progress: RenderProgress | None = None,
    ) -> Path: ...
