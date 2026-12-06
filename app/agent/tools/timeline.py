"""Línea de tiempo del video largo: convierte segmentos del original en posiciones del video editado."""

from dataclasses import dataclass
from typing import Literal

LongTransition = Literal["cut", "crossfade", "fade_black"]
DEFAULT_TRANSITION_SEC = 0.5
MIN_TRANSITION_GAP_SEC = 0.5  # Ningún segmento puede ser más corto que dos transiciones.


@dataclass(frozen=True, slots=True)
class TimelineSegment:
    """Segmento ya ubicado en la línea de tiempo del video editado."""

    title: str
    source_start: float
    source_end: float
    timeline_start: float

    @property
    def duration(self) -> float:
        return self.source_end - self.source_start

    @property
    def timeline_end(self) -> float:
        return self.timeline_start + self.duration


def build_timeline(
    segments: list[tuple[str, float, float]],
    transition: LongTransition,
    transition_sec: float = DEFAULT_TRANSITION_SEC,
) -> tuple[list[TimelineSegment], float]:
    """Calcula el inicio de cada segmento en el video editado y la duración total.

    - cut: los segmentos se pegan sin solape.
    - fade_black: cada segmento se desvanece a negro y vuelve; no consume tiempo extra.
    - crossfade: cada unión solapa `transition_sec` segundos, por eso el total se acorta.
    """
    if not segments:
        raise ValueError("Se necesita al menos un segmento para construir la línea de tiempo")

    timeline: list[TimelineSegment] = []
    cursor = 0.0
    for index, (title, start, end) in enumerate(segments):
        if end - start <= 0:
            raise ValueError(f"El segmento '{title}' tiene duración no positiva")
        if transition == "crossfade" and index > 0:
            cursor -= transition_sec
        timeline.append(TimelineSegment(title=title, source_start=start, source_end=end, timeline_start=cursor))
        cursor += end - start
    return timeline, cursor


def source_to_timeline(timeline: list[TimelineSegment], source_time: float) -> float | None:
    """Mapea un instante del video original a la línea de tiempo editada (None si está fuera de los segmentos)."""
    for seg in timeline:
        if seg.source_start <= source_time <= seg.source_end:
            return seg.timeline_start + (source_time - seg.source_start)
    return None


def validate_transition_fit(segments: list[tuple[str, float, float]], transition_sec: float) -> None:
    """Las transiciones de un segmento no pueden ser más largas que el propio segmento."""
    min_needed = transition_sec * 2 + MIN_TRANSITION_GAP_SEC
    for title, start, end in segments:
        if end - start < min_needed:
            raise ValueError(f"El segmento '{title}' es demasiado corto para la transición elegida")
