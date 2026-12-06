"""Generación de subtítulos y banners animados ASS a partir de las oraciones de Whisper."""

from dataclasses import dataclass
from pathlib import Path

from app.agent.tools.base import Sentence
from app.agent.tools.timeline import TimelineSegment
from app.agent.tools.triggers import OverlayEvent

MAX_CHARS_PER_CHUNK = 42
MIN_SPEECH_EVENT_SEC = 0.15


@dataclass(frozen=True, slots=True)
class SubtitleStyle:
    font_family: str = "DejaVu Sans"
    font_size_vertical: int = 46
    font_size_horizontal: int = 40
    text_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    primary_color: str = "#10B981"
    accent_color: str = "#F59E0B"
    banner_bg_color: str = "#09090B"


def hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    """Convierte #RRGGBB al formato ASS &HAABBGGRR."""
    clean = hex_color.strip().lstrip("#")
    if len(clean) != 6:
        clean = "FFFFFF"
    rr, gg, bb = clean[0:2], clean[2:4], clean[4:6]
    return f"&H{alpha:02X}{bb.upper()}{gg.upper()}{rr.upper()}"


def _format_ass_time(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    hours, rem = divmod(total_cs, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N").strip()


def _split_sentence(
    text: str,
    start: float,
    end: float,
    max_chars: int = MAX_CHARS_PER_CHUNK,
) -> list[tuple[float, float, str]]:
    """Divide una oración larga en bloques cortos repartiendo el tiempo proporcionalmente."""
    words = text.split()
    if not words:
        return []
    if len(text) <= max_chars:
        return [(start, end, text)]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for word in words:
        added_len = len(word) + (1 if current else 0)
        if current and current_len + added_len > max_chars:
            chunks.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += added_len
    if current:
        chunks.append(" ".join(current))

    total_chars = sum(len(chunk) for chunk in chunks) or 1
    duration = max(0.15, end - start)
    cursor = start
    result: list[tuple[float, float, str]] = []
    for index, chunk in enumerate(chunks):
        chunk_end = end if index == len(chunks) - 1 else cursor + duration * (len(chunk) / total_chars)
        result.append((cursor, chunk_end, chunk))
        cursor = chunk_end
    return result


def _banner_tag(event: OverlayEvent, width: int, height: int) -> str:
    center_x = width // 2
    if event.position == "top":
        target_y = int(height * 0.16)
    elif event.position == "center":
        target_y = int(height * 0.50)
    else:
        target_y = int(height * 0.74)

    if event.animation == "slide_up":
        return f"\\an5\\move({center_x},{target_y + 70},{center_x},{target_y},0,280)\\fad(200,250)"
    if event.animation == "pop":
        return (
            f"\\an5\\pos({center_x},{target_y})\\fscx70\\fscy70"
            "\\t(0,220,\\fscx108\\fscy108)\\t(220,380,\\fscx100\\fscy100)\\fad(120,220)"
        )
    return f"\\an5\\pos({center_x},{target_y})\\fad(300,300)"


def _speech_events(
    sentences: list[Sentence],
    window_start: float,
    window_end: float,
    time_offset: float,
) -> list[str]:
    """Eventos de diálogo de la ventana [window_start, window_end] expresados desde `time_offset`."""
    events: list[str] = []
    window_duration = max(0.0, window_end - window_start)
    for sentence in sentences:
        if sentence.end <= window_start or sentence.start >= window_end:
            continue
        rel_start = max(0.0, sentence.start - window_start)
        rel_end = min(window_duration, sentence.end - window_start)
        if rel_end - rel_start < MIN_SPEECH_EVENT_SEC:
            continue
        clean = sentence.text.strip()
        if not clean:
            continue
        for seg_start, seg_end, seg_text in _split_sentence(clean, rel_start + time_offset, rel_end + time_offset):
            escaped = _escape_ass_text(seg_text)
            if not escaped:
                continue
            events.append(
                f"Dialogue: 0,{_format_ass_time(seg_start)},{_format_ass_time(seg_end)},Default,,0,0,0,,{escaped}"
            )
    return events


def _banner_events(banner_events: list[OverlayEvent], width: int, height: int) -> list[str]:
    events: list[str] = []
    for banner in banner_events:
        text = _escape_ass_text(banner.display_text)
        if not text:
            continue
        tags = _banner_tag(banner, width, height)
        events.append(
            f"Dialogue: 1,{_format_ass_time(banner.start_rel)},{_format_ass_time(banner.end_rel)},"
            f"Banner,,0,0,0,,{{{tags}}}  {text}  "
        )
    return events


def _write_ass_document(
    events: list[str],
    *,
    width: int,
    height: int,
    cfg: SubtitleStyle,
    output_path: Path,
) -> Path:
    is_vertical = height > width
    font_size = cfg.font_size_vertical if is_vertical else cfg.font_size_horizontal
    banner_size = max(32, int(font_size * 0.92))
    margin_v = 260 if is_vertical else 60
    margin_lr = 80

    primary_ass = hex_to_ass_color(cfg.text_color, 0)
    outline_ass = hex_to_ass_color(cfg.outline_color, 0)
    banner_text_ass = hex_to_ass_color(cfg.accent_color, 0)
    banner_bg_ass = hex_to_ass_color(cfg.banner_bg_color, 45)
    banner_border_ass = hex_to_ass_color(cfg.primary_color, 0)

    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{cfg.font_family},{font_size},{primary_ass},&H0000FFFF,{outline_ass},&H80000000,"
            f"-1,0,0,0,100,100,0,0,1,4,2,2,{margin_lr},{margin_lr},{margin_v},1",
            f"Style: Banner,{cfg.font_family},{banner_size},{banner_text_ass},&H0000FFFF,{banner_border_ass},"
            f"{banner_bg_ass},-1,0,0,0,100,100,1,0,3,14,0,5,40,40,40,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(f"{header}\n" + "\n".join(events) + "\n", encoding="utf-8")
    return output_path


def write_clip_subtitles_ass(
    sentences: list[Sentence],
    *,
    clip_start: float,
    clip_end: float,
    width: int,
    height: int,
    output_path: Path,
    style: SubtitleStyle | None = None,
    include_speech: bool = True,
    banner_events: list[OverlayEvent] | None = None,
) -> Path | None:
    """Escribe un archivo .ass con los subtítulos y/o banners animados del clip.

    Devuelve la ruta generada o None si no hay eventos para escribir.
    """
    cfg = style or SubtitleStyle()
    events: list[str] = []
    if include_speech:
        events.extend(_speech_events(sentences, clip_start, clip_end, time_offset=0.0))
    events.extend(_banner_events(banner_events or [], width, height))

    if not events:
        return None
    return _write_ass_document(events, width=width, height=height, cfg=cfg, output_path=output_path)


def write_timeline_subtitles_ass(
    sentences: list[Sentence],
    *,
    timeline: list[TimelineSegment],
    width: int,
    height: int,
    output_path: Path,
    style: SubtitleStyle | None = None,
    include_speech: bool = True,
    banner_events: list[OverlayEvent] | None = None,
) -> Path | None:
    """Subtítulos para el video largo editado.

    Cada segmento toma las oraciones de su propio rango del original y las desplaza a su
    posición en la línea de tiempo. `banner_events` deben venir ya en tiempo de la línea de tiempo.
    """
    cfg = style or SubtitleStyle()
    events: list[str] = []
    for seg in timeline if include_speech else []:
        events.extend(_speech_events(sentences, seg.source_start, seg.source_end, time_offset=seg.timeline_start))
    events.extend(_banner_events(banner_events or [], width, height))

    if not events:
        return None
    return _write_ass_document(events, width=width, height=height, cfg=cfg, output_path=output_path)
