import asyncio
from pathlib import Path

from app.agent.tools.base import AudioSfxSpec, ImageOverlaySpec, RenderProgress, ToolError
from app.agent.tools.presets import FramingMode
from app.agent.tools.timeline import LongTransition, TimelineSegment

LONG_FORM_VIDEO_BITRATE = "4M"
LONG_FORM_AUDIO_BITRATE = "160k"


def _escape_ffmpeg_filter_path(path: Path) -> str:
    raw = str(path.resolve())
    return raw.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _overlay_coords(position: str, margin: int = 44) -> tuple[str, str]:
    coords = {
        "top_left": (str(margin), str(margin)),
        "top_right": (f"W-w-{margin}", str(margin)),
        "bottom_left": (str(margin), f"H-h-{margin}"),
        "bottom_right": (f"W-w-{margin}", f"H-h-{margin}"),
        "top": ("(W-w)/2", "H*0.12"),
        "center": ("(W-w)/2", "(H-h)/2"),
        "bottom": ("(W-w)/2", "H*0.64"),
    }
    return coords.get(position, coords["top_right"])


def _blurred_background(width: int, height: int) -> str:
    """Fondo difuminado calculado en 1/8 de resolución y luego escalado de vuelta.

    Difuminar a 1080p completo era el cuello de botella del render (~12 s por cada 10 s de video).
    Hacerlo en miniatura da el mismo efecto visual y es unas 6 veces más rápido.
    """
    small_w = max(16, width // 8)
    small_h = max(16, height // 8)
    return (
        f"[0:v]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,"
        f"crop={small_w}:{small_h},boxblur=3:2,"
        f"scale={width}:{height}:flags=bilinear[bg]"
    )


def _overlay_chain(
    *,
    base_label: str,
    overlays: list[ImageOverlaySpec],
    first_input_index: int,
    target_w: int,
    subtitle_path: Path | None,
    out_label: str,
) -> str:
    """Superpone imágenes/videos con alfa sobre `base_label`, aplica subtítulos y deja el resultado en `out_label`.

    Las entradas de overlay empiezan en `first_input_index` dentro de la línea de comandos de FFmpeg.
    """
    parts: list[str] = []
    current_label = base_label
    for offset, ov in enumerate(overlays):
        index = first_input_index + offset
        img_w = max(48, int(target_w * ov.scale_pct / 100))
        # Convertir a RGBA antes de escalar con Lanczos evita halos y dientes de sierra en logos PNG.
        img_chain = [
            f"[{index}:v]format=rgba",
            f"scale={img_w}:-1:flags=lanczos+accurate_rnd+full_chroma_int",
        ]
        if ov.opacity < 0.99:
            img_chain.append(f"colorchannelmixer=aa={ov.opacity:.2f}")
        parts.append(",".join(img_chain) + f"[ov{index}]")

        x_expr, y_expr = _overlay_coords(ov.position)
        if not ov.is_video and ov.animation == "slide_up" and ov.start_sec is not None:
            y_expr = f"{y_expr}+max(0\\,60*(1-(t-{ov.start_sec:.2f})/0.30))"

        enable_expr = ""
        if ov.start_sec is not None and ov.end_sec is not None:
            enable_expr = f":enable='between(t,{ov.start_sec:.2f},{ov.end_sec:.2f})'"

        end_mode = "eof_action=pass" if ov.is_video else "shortest=1"
        next_label = f"olay{index}"
        # format=yuv444 evita el submuestreo 4:2:0 durante la mezcla alfa (mantiene nítidos los bordes rojos/finos).
        parts.append(
            f"[{current_label}][ov{index}]"
            f"overlay=x={x_expr}:y={y_expr}{enable_expr}:{end_mode}:format=yuv444[{next_label}]"
        )
        current_label = next_label

    if subtitle_path is not None:
        parts.append(f"[{current_label}]ass='{_escape_ffmpeg_filter_path(subtitle_path)}'[{out_label}]")
    else:
        parts.append(f"[{current_label}]null[{out_label}]")
    return ";".join(parts)


def build_video_filter(
    *,
    width: int | None,
    height: int | None,
    framing_mode: FramingMode,
    subtitle_path: Path | None,
    image_overlays: list[ImageOverlaySpec] | None = None,
) -> tuple[str | None, bool]:
    """Construye el filtro de video de FFmpeg.

    Devuelve (filtro, usa_filter_complex).
    """
    overlays = image_overlays or []
    sub_suffix = f",ass='{_escape_ffmpeg_filter_path(subtitle_path)}'" if subtitle_path is not None else ""

    if not overlays:
        if width is None or height is None:
            if subtitle_path is None:
                return None, False
            return f"ass='{_escape_ffmpeg_filter_path(subtitle_path)}'", False

        if framing_mode == "blur_bg":
            graph = (
                f"{_blurred_background(width, height)};"
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1{sub_suffix}[v]"
            )
            return graph, True

        vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1{sub_suffix}"
        return vf, False

    # Con overlays de imágenes siempre usamos filter_complex.
    parts: list[str] = []
    target_w = width or 1080
    if width is not None and height is not None:
        if framing_mode == "blur_bg":
            parts.append(_blurred_background(width, height))
            parts.append(f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease[fg]")
            parts.append("[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[base0]")
        else:
            parts.append(
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},setsar=1[base0]"
            )
    else:
        parts.append("[0:v]setsar=1[base0]")

    parts.append(
        _overlay_chain(
            base_label="base0",
            overlays=overlays,
            first_input_index=1,
            target_w=target_w,
            subtitle_path=subtitle_path,
            out_label="v",
        )
    )
    return ";".join(parts), True


def parse_progress_seconds(line: str) -> float | None:
    """Extrae el tiempo procesado (en segundos) de una línea de `ffmpeg -progress pipe:1`."""
    if not line.startswith("out_time_us="):
        return None
    try:
        return int(line.split("=", 1)[1]) / 1_000_000
    except ValueError:
        return None


def _escape_ffmetadata(value: str) -> str:
    for char in ("\\", "=", ";", "#", "\n"):
        value = value.replace(char, f"\\{char}")
    return value


def write_chapters_ffmetadata(path: Path, chapters: list[tuple[str, float, float]]) -> Path:
    """Escribe capítulos en formato ffmetadata (tiempos en milisegundos)."""
    lines = [";FFMETADATA1"]
    for title, start, end in chapters:
        lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={max(0, round(start * 1000))}",
                f"END={max(0, round(end * 1000))}",
                f"title={_escape_ffmetadata(title)}",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _segment_chain(index: int, seg: TimelineSegment, transition: LongTransition, transition_sec: float) -> str:
    """Filtros de cada segmento: reinicia el tiempo y, si aplica, funde a negro al inicio y al final."""
    video = f"[{index}:v]setpts=PTS-STARTPTS"
    audio = f"[{index}:a]asetpts=PTS-STARTPTS"
    if transition == "fade_black":
        fade_out_at = max(0.0, seg.duration - transition_sec)
        video += f",fade=t=in:st=0:d={transition_sec:.3f},fade=t=out:st={fade_out_at:.3f}:d={transition_sec:.3f}"
        audio += f",afade=t=in:st=0:d={transition_sec:.3f},afade=t=out:st={fade_out_at:.3f}:d={transition_sec:.3f}"
    return f"{video}[sv{index}];{audio}[sa{index}]"


def _join_chain(count: int, timeline: list[TimelineSegment], transition: LongTransition, transition_sec: float) -> str:
    """Une los segmentos en las etiquetas [vcat] y [acat] según la transición elegida."""
    if transition == "crossfade" and count > 1:
        video_parts: list[str] = []
        audio_parts: list[str] = []
        prev_v, prev_a = "sv0", "sa0"
        for k in range(1, count):
            next_v, next_a = f"xv{k}", f"xa{k}"
            # El offset es el instante donde empieza la transición dentro del video acumulado.
            video_parts.append(
                f"[{prev_v}][sv{k}]xfade=transition=fade:duration={transition_sec:.3f}"
                f":offset={timeline[k].timeline_start:.3f}[{next_v}]"
            )
            audio_parts.append(f"[{prev_a}][sa{k}]acrossfade=d={transition_sec:.3f}[{next_a}]")
            prev_v, prev_a = next_v, next_a
        video_parts.append(f"[{prev_v}]null[vcat]")
        audio_parts.append(f"[{prev_a}]anull[acat]")
        return ";".join(video_parts + audio_parts)

    pairs = "".join(f"[sv{i}][sa{i}]" for i in range(count))
    return f"{pairs}concat=n={count}:v=1:a=1[vcat][acat]"


class FFmpegRenderer:
    """Corta clips del video fuente y los re-codifica con FFmpeg."""

    def __init__(self, ffmpeg_bin: str, ffprobe_bin: str, video_encoder: str) -> None:
        self._ffmpeg = ffmpeg_bin
        self._ffprobe = ffprobe_bin
        self._encoder = video_encoder

    async def probe_duration(self, path: Path) -> float:
        out, err, code = await self._run(
            self._ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        )
        if code != 0:
            raise ToolError(f"ffprobe no pudo leer el video: {err[-300:]}")
        try:
            return float(out.strip())
        except ValueError as exc:
            raise ToolError("ffprobe devolvió una duración inválida") from exc

    async def probe_size(self, path: Path) -> tuple[int, int]:
        out, err, code = await self._run(
            self._ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0:s=x",
            str(path),
        )
        parts = out.strip().split("x")
        if code != 0 or len(parts) != 2 or not all(part.isdigit() for part in parts):
            raise ToolError(f"ffprobe no pudo leer las dimensiones del video: {err[-300:]}")
        return int(parts[0]), int(parts[1])

    async def has_audio(self, path: Path) -> bool:
        out, _, code = await self._run(
            self._ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(path),
        )
        return code == 0 and bool(out.strip())

    async def extract_frame(self, source: str | Path, timestamp_sec: float, output: Path) -> Path:
        """Extrae un único fotograma PNG del video (ruta local o URL HTTP/R2) en `timestamp_sec`."""
        output.parent.mkdir(parents=True, exist_ok=True)
        ts = max(0.0, float(timestamp_sec))
        _, err, code = await self._run(
            self._ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(output),
        )
        if code != 0 or not output.is_file():
            raise ToolError(f"FFmpeg no pudo extraer el fotograma: {err[-300:]}")
        return output

    async def extract_span_frames(
        self,
        source: str | Path,
        start_sec: float,
        end_sec: float,
        output_dir: Path,
        *,
        fps: float = 2.5,
    ) -> list[tuple[float, Path]]:
        """Extrae fotogramas de un tramo en una sola pasada. Devuelve (timestamp, ruta)."""
        output_dir.mkdir(parents=True, exist_ok=True)
        start = max(0.0, float(start_sec))
        duration = max(0.4, float(end_sec) - start)
        rate = max(0.5, float(fps))
        pattern = output_dir / "span_%04d.jpg"
        # -ss después de -i: el instante etiquetado coincide con el fotograma extraído.
        _, err, code = await self._run(
            self._ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-vf",
            f"fps={rate:.3f}",
            "-q:v",
            "3",
            str(pattern),
        )
        frames = sorted(output_dir.glob("span_*.jpg"))
        if code != 0 or not frames:
            raise ToolError(f"FFmpeg no pudo extraer fotogramas del tramo: {err[-300:]}")
        stamped: list[tuple[float, Path]] = []
        for index, path in enumerate(frames):
            stamped.append((round(start + index / rate, 3), path))
        return stamped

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
    ) -> Path:
        output.parent.mkdir(parents=True, exist_ok=True)
        valid_overlays = [ov for ov in (image_overlays or []) if ov.path.is_file()]
        valid_sfx = [sfx for sfx in (audio_sfx or []) if sfx.path.is_file()]
        video_filter, use_complex = build_video_filter(
            width=width,
            height=height,
            framing_mode=framing_mode,
            subtitle_path=subtitle_path,
            image_overlays=valid_overlays,
        )

        clip_duration = max(0.5, end - start)
        cmd: list[str] = [
            self._ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-progress",
            "pipe:1",
            "-nostats",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(source),
        ]
        for ov in valid_overlays:
            if ov.is_video:
                offset = max(0.0, ov.start_sec or 0.0)
                cmd.extend(["-itsoffset", f"{offset:.3f}", "-i", str(ov.path)])
            else:
                cmd.extend(["-loop", "1", "-t", f"{clip_duration:.3f}", "-i", str(ov.path)])

        sfx_input_start = 1 + len(valid_overlays)
        for sfx in valid_sfx:
            cmd.extend(["-i", str(sfx.path)])

        cmd.extend(["-t", f"{clip_duration:.3f}"])
        if valid_sfx:
            filter_parts: list[str] = []
            if video_filter is not None:
                if use_complex:
                    filter_parts.append(video_filter)
                else:
                    filter_parts.append(f"[0:v]{video_filter}[v]")
                video_map = "[v]"
            else:
                video_map = "0:v"

            mix_labels = ["[0:a]"]
            for idx, sfx in enumerate(valid_sfx):
                in_idx = sfx_input_start + idx
                delay_ms = max(0, int(round(sfx.start_sec * 1000)))
                label = f"sfx{idx}"
                filter_parts.append(f"[{in_idx}:a]adelay={delay_ms}|{delay_ms},volume={sfx.volume:.2f}[{label}]")
                mix_labels.append(f"[{label}]")
            filter_parts.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0[a]"
            )
            cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", video_map, "-map", "[a]"])
        elif video_filter is not None:
            if use_complex:
                cmd.extend(["-filter_complex", video_filter, "-map", "[v]", "-map", "0:a?"])
            else:
                cmd.extend(["-vf", video_filter])

        cmd.extend(
            [
                "-c:v",
                self._encoder,
                "-b:v",
                "3M",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(output),
            ]
        )

        _, err, code = await self._run_with_progress(cmd, clip_duration, on_progress)
        if code != 0 or not output.is_file():
            raise ToolError(f"FFmpeg falló al renderizar el clip: {err[-300:]}")
        if on_progress is not None:
            await on_progress(100.0)
        return output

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
    ) -> Path:
        """Une varios segmentos del mismo video fuente en un solo archivo editado.

        Un solo proceso de FFmpeg hace el corte, las transiciones, los overlays, los subtítulos,
        el audio y los capítulos. Los tiempos de `image_overlays`, `audio_sfx` y `subtitle_path`
        deben venir expresados en la línea de tiempo editada.
        """
        if not timeline:
            raise ToolError("El video largo no tiene segmentos para renderizar")
        if not await self.has_audio(source):
            raise ToolError("El video fuente no tiene pista de audio; el modo video largo la necesita")

        output.parent.mkdir(parents=True, exist_ok=True)
        total_sec = timeline[-1].timeline_end
        source_width, _ = await self.probe_size(source)
        valid_overlays = [ov for ov in (image_overlays or []) if ov.path.is_file()]
        valid_sfx = [sfx for sfx in (audio_sfx or []) if sfx.path.is_file()]

        count = len(timeline)
        cmd: list[str] = [self._ffmpeg, "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
        for seg in timeline:
            cmd.extend(["-ss", f"{seg.source_start:.3f}", "-t", f"{seg.duration:.3f}", "-i", str(source)])

        overlay_input_start = count
        for ov in valid_overlays:
            if ov.is_video:
                offset = max(0.0, ov.start_sec or 0.0)
                cmd.extend(["-itsoffset", f"{offset:.3f}", "-i", str(ov.path)])
            else:
                cmd.extend(["-loop", "1", "-t", f"{total_sec:.3f}", "-i", str(ov.path)])

        sfx_input_start = overlay_input_start + len(valid_overlays)
        for sfx in valid_sfx:
            cmd.extend(["-i", str(sfx.path)])

        chapters_input: int | None = None
        if chapters:
            meta_path = output.with_name(f"{output.stem}.chapters.ffmeta")
            write_chapters_ffmetadata(meta_path, chapters)
            chapters_input = sfx_input_start + len(valid_sfx)
            cmd.extend(["-f", "ffmetadata", "-i", str(meta_path)])

        segment_filters = ";".join(_segment_chain(i, seg, transition, transition_sec) for i, seg in enumerate(timeline))
        join = _join_chain(count, timeline, transition, transition_sec)
        video_graph = _overlay_chain(
            base_label="vcat",
            overlays=valid_overlays,
            first_input_index=overlay_input_start,
            target_w=source_width,
            subtitle_path=subtitle_path,
            out_label="v",
        )
        filter_parts = [segment_filters, join, video_graph]

        if valid_sfx:
            mix_labels = ["[acat]"]
            for idx, sfx in enumerate(valid_sfx):
                in_idx = sfx_input_start + idx
                delay_ms = max(0, int(round(sfx.start_sec * 1000)))
                label = f"sfx{idx}"
                filter_parts.append(f"[{in_idx}:a]adelay={delay_ms}|{delay_ms},volume={sfx.volume:.2f}[{label}]")
                mix_labels.append(f"[{label}]")
            filter_parts.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0[a]"
            )
            audio_map = "[a]"
        else:
            audio_map = "[acat]"

        cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[v]", "-map", audio_map])
        # Sin capítulos propios se descartan los del original: sus tiempos ya no coinciden con el video editado.
        cmd.extend(["-map_chapters", str(chapters_input) if chapters_input is not None else "-1"])
        cmd.extend(
            [
                "-t",
                f"{total_sec:.3f}",
                "-c:v",
                self._encoder,
                "-b:v",
                LONG_FORM_VIDEO_BITRATE,
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                LONG_FORM_AUDIO_BITRATE,
                "-movflags",
                "+faststart",
                str(output),
            ]
        )

        try:
            _, err, code = await self._run_with_progress(cmd, total_sec, on_progress)
        finally:
            if chapters:
                output.with_name(f"{output.stem}.chapters.ffmeta").unlink(missing_ok=True)
        if code != 0 or not output.is_file():
            raise ToolError(f"FFmpeg falló al unir el video largo: {err[-300:]}")
        if on_progress is not None:
            await on_progress(100.0)
        return output

    @staticmethod
    async def _run(*args: str) -> tuple[str, str, int]:
        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise ToolError(f"No se encontró el binario '{args[0]}' en el sistema") from exc
        stdout, stderr = await process.communicate()
        return (
            stdout.decode("utf-8", errors="replace"),
            stderr.decode("utf-8", errors="replace"),
            process.returncode or 0,
        )

    @staticmethod
    async def _run_with_progress(
        args: list[str],
        total_sec: float,
        on_progress: RenderProgress | None,
    ) -> tuple[str, str, int]:
        """Ejecuta FFmpeg leyendo su progreso por stdout mientras se consume stderr en paralelo."""
        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise ToolError(f"No se encontró el binario '{args[0]}' en el sistema") from exc
        if process.stdout is None or process.stderr is None:
            raise ToolError("No se pudo capturar la salida de FFmpeg")

        stderr_chunks: list[bytes] = []

        async def read_stderr() -> None:
            assert process.stderr is not None
            stderr_chunks.append(await process.stderr.read())

        async def read_progress() -> None:
            assert process.stdout is not None
            last_pct = -1.0
            while True:
                raw = await process.stdout.readline()
                if not raw:
                    break
                seconds = parse_progress_seconds(raw.decode("utf-8", errors="replace").strip())
                if seconds is None or on_progress is None:
                    continue
                pct = min(99.0, round(seconds / total_sec * 100, 1))
                if pct - last_pct >= 1.0:
                    last_pct = pct
                    await on_progress(pct)

        await asyncio.gather(read_stderr(), read_progress())
        code = await process.wait()
        return "", b"".join(stderr_chunks).decode("utf-8", errors="replace"), code or 0
