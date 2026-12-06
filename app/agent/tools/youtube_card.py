"""Generador de tarjeta animada estilo YouTube (logo + Suscribirse + campana) con canal alfa."""

import asyncio
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.agent.tools.base import ToolError

CARD_W = 820
CARD_H = 220
FPS = 30


def _resolve_font(font_family: str, size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    query = f"{font_family}:bold" if bold else font_family
    patterns = (
        query,
        "DejaVu Sans:bold" if bold else "DejaVu Sans",
        "Liberation Sans:bold" if bold else "Liberation Sans",
    )
    for pattern in patterns:
        try:
            raw = subprocess.check_output(
                ["fc-match", "-f", "%{file}\t%{lang}\n", pattern],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            ).strip()
            path, _, langs = raw.partition("\t")
            lang_set = set(langs.split("|")) if langs else set()
            # Descarta fuentes sin soporte latino (p. ej. Madan/Devanagari) que dejan el texto en blanco.
            if not (lang_set & {"es", "en"}):
                continue
            if path and Path(path).is_file():
                return ImageFont.truetype(path, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _hex_rgb(hex_color: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    clean = hex_color.strip().lstrip("#")
    if len(clean) != 6:
        return fallback
    try:
        return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))
    except ValueError:
        return fallback


def _prepare_circular_avatar(
    logo_path: Path | None,
    diameter: int,
    channel_name: str,
    primary_rgb: tuple[int, int, int],
    font_family: str,
) -> Image.Image:
    avatar = Image.new("RGBA", (diameter, diameter), (0, 0, 0, 0))
    mask = Image.new("L", (diameter, diameter), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, diameter - 1, diameter - 1), fill=255)

    if logo_path is not None and logo_path.is_file():
        try:
            with Image.open(logo_path) as raw:
                src = raw.convert("RGBA")
                side = min(src.width, src.height)
                left = (src.width - side) // 2
                top = (src.height - side) // 2
                cropped = src.crop((left, top, left + side, top + side)).resize(
                    (diameter, diameter),
                    Image.Resampling.LANCZOS,
                )
            bg = Image.new("RGBA", (diameter, diameter), (245, 245, 247, 255))
            bg.alpha_composite(cropped)
            avatar.paste(bg, (0, 0), mask)
            return avatar
        except Exception:
            pass

    draw = ImageDraw.Draw(avatar)
    draw.ellipse((0, 0, diameter - 1, diameter - 1), fill=(*primary_rgb, 255))
    initial = (channel_name.strip()[:1] or "C").upper()
    font = _resolve_font(font_family, int(diameter * 0.5), bold=True)
    bbox = draw.textbbox((0, 0), initial, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(((diameter - tw) / 2, (diameter - th) / 2 - bbox[1]), initial, fill=(255, 255, 255, 255), font=font)
    return avatar


def _draw_bell(
    canvas: Image.Image,
    cx: int,
    cy: int,
    *,
    active: bool,
    ring_angle: float,
    alpha: int,
) -> None:
    size = 76
    bell_img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(bell_img)
    color = (24, 24, 27, alpha) if active else (113, 113, 122, alpha)
    mid = size // 2

    # Cuerpo de la campana
    d.pieslice((mid - 14, 16, mid + 14, 44), 180, 360, fill=color)
    d.rectangle((mid - 14, 28, mid + 14, 46), fill=color)
    d.rounded_rectangle((mid - 19, 44, mid + 19, 51), radius=3, fill=color)
    d.ellipse((mid - 5, 51, mid + 5, 59), fill=color)
    d.ellipse((mid - 3, 12, mid + 3, 18), fill=color)

    if active:
        # Ondas de vibración a los lados
        d.arc((mid - 28, 16, mid - 12, 42), 130, 230, fill=color, width=3)
        d.arc((mid + 12, 16, mid + 28, 42), -50, 50, fill=color, width=3)

    rotated = bell_img.rotate(ring_angle, resample=Image.Resampling.BICUBIC, expand=False)
    canvas.alpha_composite(rotated, (cx - size // 2, cy - size // 2))


def _draw_cursor(draw: ImageDraw.ImageDraw, x: int, y: int, *, alpha: int, clicking: bool) -> None:
    scale = 0.88 if clicking else 1.0
    pts = [
        (x, y),
        (x, int(y + 34 * scale)),
        (int(x + 9 * scale), int(y + 26 * scale)),
        (int(x + 16 * scale), int(y + 39 * scale)),
        (int(x + 21 * scale), int(y + 36 * scale)),
        (int(x + 14 * scale), int(y + 23 * scale)),
        (int(x + 25 * scale), int(y + 23 * scale)),
    ]
    if clicking:
        draw.ellipse((x - 12, y - 12, x + 12, y + 12), outline=(230, 33, 23, int(alpha * 0.8)), width=3)
    draw.polygon(pts, fill=(255, 255, 255, alpha), outline=(24, 24, 27, alpha))


def _ease_out_cubic(t: float) -> float:
    clamped = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - clamped) ** 3


def _render_frames(
    *,
    channel_name: str,
    channel_handle: str,
    logo_path: Path | None,
    font_family: str,
    primary_color: str,
    duration_sec: float,
) -> bytes:
    total_frames = max(24, int(round(duration_sec * FPS)))
    primary_rgb = _hex_rgb(primary_color, (16, 185, 129))
    avatar = _prepare_circular_avatar(logo_path, 96, channel_name, primary_rgb, font_family)
    name_font = _resolve_font(font_family, 30, bold=True)
    handle_font = _resolve_font(font_family, 20, bold=False)
    btn_font = _resolve_font(font_family, 24, bold=True)

    card_left = 26
    card_w = CARD_W - 52
    card_h = 136
    base_y = 32

    chunks: list[bytes] = []
    for frame_idx in range(total_frames):
        progress = frame_idx / max(1, total_frames - 1)

        # Entrada (0..0.15) y salida (0.85..1.0)
        if progress < 0.15:
            e = _ease_out_cubic(progress / 0.15)
            y_offset = int((1.0 - e) * 60)
            alpha = int(255 * e)
        elif progress > 0.85:
            e = _ease_out_cubic((1.0 - progress) / 0.15)
            y_offset = int((1.0 - e) * 40)
            alpha = int(255 * e)
        else:
            y_offset = 0
            alpha = 255

        img = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        card_top = base_y + y_offset

        # Sombra y tarjeta blanca redondeada
        draw.rounded_rectangle(
            (card_left + 4, card_top + 8, card_left + card_w + 4, card_top + card_h + 8),
            radius=28,
            fill=(0, 0, 0, int(alpha * 0.35)),
        )
        draw.rounded_rectangle(
            (card_left, card_top, card_left + card_w, card_top + card_h),
            radius=28,
            fill=(255, 255, 255, alpha),
            outline=(228, 228, 231, alpha),
            width=2,
        )

        # Avatar circular con el logo del canal
        if alpha < 255:
            faded_avatar = avatar.copy()
            r, g, b, a_ch = faded_avatar.split()
            a_ch = a_ch.point(lambda p, a=alpha: int(p * a / 255))
            faded_avatar = Image.merge("RGBA", (r, g, b, a_ch))
            img.alpha_composite(faded_avatar, (card_left + 22, card_top + 20))
        else:
            img.alpha_composite(avatar, (card_left + 22, card_top + 20))

        # Nombre y handle del canal
        text_x = card_left + 136
        draw.text((text_x, card_top + 32), channel_name[:22], fill=(24, 24, 27, alpha), font=name_font)
        if channel_handle.strip():
            draw.text((text_x, card_top + 74), channel_handle[:26], fill=(113, 113, 122, alpha), font=handle_font)

        # Estado del botón Suscribirse -> Suscrito
        subscribed = progress >= 0.42
        clicking_btn = 0.38 <= progress <= 0.45
        bell_active = progress >= 0.64
        clicking_bell = 0.61 <= progress <= 0.67

        btn_w = 186 if not subscribed else 164
        btn_h = 56
        btn_x = card_left + card_w - 270
        btn_y = card_top + (card_h - btn_h) // 2
        if clicking_btn:
            btn_y += 2

        btn_fill = (229, 231, 235, alpha) if subscribed else (230, 33, 23, alpha)
        btn_text_color = (24, 24, 27, alpha) if subscribed else (255, 255, 255, alpha)
        btn_label = "Suscrito" if subscribed else "Suscribirse"

        draw.rounded_rectangle((btn_x, btn_y, btn_x + btn_w, btn_y + btn_h), radius=28, fill=btn_fill)
        tb = draw.textbbox((0, 0), btn_label, font=btn_font)
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        draw.text(
            (btn_x + (btn_w - tw) / 2, btn_y + (btn_h - th) / 2 - tb[1]),
            btn_label,
            fill=btn_text_color,
            font=btn_font,
        )

        # Campana al lado del botón (aparece tras suscribirse)
        bell_cx = card_left + card_w - 54
        bell_cy = card_top + card_h // 2
        if subscribed:
            ring_angle = 0.0
            if 0.64 <= progress <= 0.84:
                ring_angle = math.sin((progress - 0.64) * 45.0) * 18.0
            _draw_bell(img, bell_cx, bell_cy, active=bell_active, ring_angle=ring_angle, alpha=alpha)

        # Cursor animado: entra -> clic en botón -> va a campana -> clic -> sale
        if 0.16 <= progress <= 0.78:
            btn_cx = btn_x + btn_w // 2
            btn_cy = btn_y + btn_h // 2
            if progress < 0.38:
                t = _ease_out_cubic((progress - 0.16) / 0.22)
                cx = int(btn_cx + (1.0 - t) * 140)
                cy = int(btn_cy + (1.0 - t) * 90)
            elif progress < 0.48:
                cx, cy = btn_cx, btn_cy
            elif progress < 0.61:
                t = _ease_out_cubic((progress - 0.48) / 0.13)
                cx = int(btn_cx + t * (bell_cx - btn_cx))
                cy = int(btn_cy + t * (bell_cy - btn_cy))
            elif progress < 0.70:
                cx, cy = bell_cx, bell_cy
            else:
                t = _ease_out_cubic((progress - 0.70) / 0.08)
                cx = int(bell_cx + t * 90)
                cy = int(bell_cy + t * 70)
            _draw_cursor(draw, cx, cy, alpha=alpha, clicking=clicking_btn or clicking_bell)

        chunks.append(img.tobytes())

    return b"".join(chunks)


async def render_youtube_subscribe_mov(
    *,
    ffmpeg_bin: str,
    output_path: Path,
    channel_name: str,
    channel_handle: str,
    logo_path: Path | None,
    font_family: str,
    primary_color: str,
    duration_sec: float = 3.5,
) -> Path:
    """Genera un archivo .mov transparente (RGBA) con la animación de Suscribirse + campana."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_frames = await asyncio.to_thread(
        _render_frames,
        channel_name=channel_name,
        channel_handle=channel_handle,
        logo_path=logo_path,
        font_family=font_family,
        primary_color=primary_color,
        duration_sec=duration_sec,
    )

    process = await asyncio.create_subprocess_exec(
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{CARD_W}x{CARD_H}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-c:v",
        "png",
        "-pix_fmt",
        "rgba",
        str(output_path),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await process.communicate(input=raw_frames)
    if (process.returncode or 0) != 0 or not output_path.is_file():
        raise ToolError(f"FFmpeg no pudo generar la tarjeta YouTube: {stderr.decode('utf-8', errors='replace')[-250:]}")
    return output_path
