"""Compositor de miniaturas: landscape 1280x720 o vertical 1080x1920 (Shorts/Reels/TikTok)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.agent.tools.face_gaze import crop_face_window, estimate_camera_gaze
from app.agent.tools.presenter import crop_code_panel
from app.agent.tools.thumb_brands import ToolBrand, render_tool_card
from app.agent.tools.youtube_card import _hex_rgb, _resolve_font

THUMB_W = 1280
THUMB_H = 720
VERTICAL_THUMB_W = 1080
VERTICAL_THUMB_H = 1920

ThumbnailTemplate = Literal["split_highlight", "alert_banner", "clean_center", "frame_classic"]
IllustrationPosition = Literal["top_left", "bottom_left", "top_right", "bottom_right", "center_left"]
ThumbnailOrientation = Literal["landscape", "portrait"]

TEMPLATE_META: dict[ThumbnailTemplate, dict[str, str]] = {
    "split_highlight": {
        "label": "Cara",
        "description": "Tu cara a pantalla completa con la palabra clave en amarillo.",
    },
    "alert_banner": {
        "label": "Anuncio",
        "description": "Cara arriba, aviso amarillo, titular en pastilla blanca y tarjetas.",
    },
    "clean_center": {
        "label": "Impacto",
        "description": "Cara señalando y titular grande en dos líneas.",
    },
    "frame_classic": {
        "label": "Gráfico",
        "description": "Titular enorme y tarjeta de producto, con tu cara recortada.",
    },
}

TEMPLATE_META_VERTICAL = TEMPLATE_META

_FONT_BLACK = Path("/usr/share/fonts/julietaula-montserrat-fonts/Montserrat-Black.otf")
_FONT_EXTRA = Path("/usr/share/fonts/julietaula-montserrat-fonts/Montserrat-ExtraBold.otf")
_FONT_BOLD = Path("/usr/share/fonts/julietaula-montserrat-fonts/Montserrat-Bold.otf")

_YELLOW = (255, 214, 10)
_LIME = (184, 242, 56)
_ORANGE = (255, 122, 24)
_INK = (12, 12, 14)


@dataclass(frozen=True, slots=True)
class HeadlineToken:
    text: str
    highlighted: bool


def parse_headline_tokens(headline: str) -> list[HeadlineToken]:
    """Convierte 'LO *PRIMERO* QUE MIRO' en tokens indicando qué palabras llevan bloque de resalte."""
    clean = " ".join(headline.strip().split())
    if not clean:
        return []
    tokens: list[HeadlineToken] = []
    for match in re.finditer(r"\*([^*]+)\*|([^*]+)", clean):
        highlighted_part = match.group(1)
        normal_part = match.group(2)
        if highlighted_part is not None:
            for word in highlighted_part.strip().split():
                tokens.append(HeadlineToken(text=word.upper(), highlighted=True))
        elif normal_part is not None:
            for word in normal_part.strip().split():
                tokens.append(HeadlineToken(text=word.upper(), highlighted=False))
    return tokens


def resolve_thumb_size(orientation: ThumbnailOrientation) -> tuple[int, int]:
    if orientation == "portrait":
        return VERTICAL_THUMB_W, VERTICAL_THUMB_H
    return THUMB_W, THUMB_H


def _thumb_font(size: int, *, black: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _FONT_BLACK if black else _FONT_EXTRA
    if not path.is_file():
        path = _FONT_BOLD
    if path.is_file():
        return ImageFont.truetype(str(path), size=size)
    return _resolve_font("Montserrat", size, bold=True)


# YouTube recorta el 9:16 a 2:3. El contenido importante queda entre estas marcas.
_SAFE_TOP = 176
_SAFE_BOTTOM = 1744


def _fit_cover(
    img: Image.Image,
    width: int,
    height: int,
    *,
    focus: tuple[float, float] = (0.5, 0.38),
    sharpen: bool = False,
) -> Image.Image:
    src = img.convert("RGBA")
    scale = max(width / max(1, src.width), height / max(1, src.height))
    nw, nh = max(1, int(src.width * scale)), max(1, int(src.height * scale))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left = int((nw - width) * focus[0])
    top = int((nh - height) * focus[1])
    left = max(0, min(left, nw - width))
    top = max(0, min(top, nh - height))
    cropped = resized.crop((left, top, left + width, top + height))
    if not sharpen:
        return cropped
    rgb = cropped.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.3, percent=145, threshold=2))
    return rgb.convert("RGBA")


def _face_cover(photo: Image.Image, width: int, height: int) -> Image.Image:
    """Llena el marco con la cabeza completa: no corta frente ni ojos."""
    rgb = photo.convert("RGBA")
    gaze = estimate_camera_gaze(rgb)
    if gaze.detected and gaze.eye_dist >= 8:
        top = max(0, int(gaze.center_y - gaze.eye_dist * 2.75))
        bottom = min(rgb.height, int(gaze.center_y + gaze.eye_dist * 4.15))
        region_h = max(32, bottom - top)
        want_w = max(32, int(region_h * width / max(1, height)))
        if want_w < rgb.width:
            left = int(gaze.center_x - want_w / 2)
            left = max(0, min(rgb.width - want_w, left))
            rgb = rgb.crop((left, top, left + want_w, bottom))
        else:
            rgb = rgb.crop((0, top, rgb.width, bottom))
    scale = max(width / max(1, rgb.width), height / max(1, rgb.height))
    nw, nh = max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale))
    resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - width) // 2)
    if nh < height or nw < width:
        canvas = Image.new("RGBA", (width, height), (12, 12, 14, 255))
        canvas.paste(resized, ((width - nw) // 2, 0))
        cropped = canvas
    else:
        # El recorte vertical empieza arriba para conservar pelo y frente; sobra el torso.
        cropped = resized.crop((left, 0, left + width, height))
    sharp = cropped.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.05, percent=112, threshold=2))
    return sharp.convert("RGBA")


def _fit_code_panel(img: Image.Image, width: int, height: int) -> Image.Image:
    """Escala el editor al ancho del panel y recorta solo el aire inferior, nunca el texto."""
    src = img.convert("RGBA")
    scale = min(width / max(1, src.width), height / max(1, src.height))
    nw, nh = max(1, int(src.width * scale)), max(1, int(src.height * scale))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    if nw == width:
        return resized
    canvas = Image.new("RGBA", (width, nh), (18, 18, 20, 255))
    canvas.paste(resized, ((width - nw) // 2, 0))
    return canvas


def _fit_contain_box(img: Image.Image, width: int, height: int, fill: tuple[int, int, int]) -> Image.Image:
    """Encaja la imagen completa dentro de la caja, sin cortar el código."""
    canvas = Image.new("RGBA", (width, height), (*fill, 255))
    src = img.convert("RGBA")
    scale = min(width / max(1, src.width), height / max(1, src.height))
    nw, nh = max(1, int(src.width * scale)), max(1, int(src.height * scale))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(resized, ((width - nw) // 2, (height - nh) // 2))
    return canvas


def _fit_contain(img: Image.Image, max_w: int, max_h: int) -> Image.Image:
    rgba = img.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox is not None:
        rgba = rgba.crop(bbox)
    scale = min(max_w / max(1, rgba.width), max_h / max(1, rgba.height))
    nw = max(1, int(rgba.width * scale))
    nh = max(1, int(rgba.height * scale))
    return rgba.resize((nw, nh), Image.Resampling.LANCZOS)


ThumbFont = ImageFont.FreeTypeFont | ImageFont.ImageFont


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ThumbFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _wrap_words(words: list[str], draw: ImageDraw.ImageDraw, font: ThumbFont, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if current and _text_size(draw, candidate, font)[0] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def _fit_lines(
    words: list[str],
    draw: ImageDraw.ImageDraw,
    *,
    max_width: int,
    max_lines: int,
    start_size: int,
    min_size: int,
) -> tuple[ThumbFont, list[str], int]:
    size = start_size
    font = _thumb_font(size)
    lines = _wrap_words(words, draw, font, max_width)
    while size > min_size:
        too_wide = any(_text_size(draw, line, font)[0] > max_width for line in lines)
        if len(lines) <= max_lines and not too_wide:
            break
        size -= 4
        font = _thumb_font(size)
        lines = _wrap_words(words, draw, font, max_width)
    return font, lines[:max_lines], size


def _draw_centered_lines(
    canvas: Image.Image,
    lines: list[str],
    *,
    font: ThumbFont,
    fill: tuple[int, int, int],
    top: int,
    stroke: int = 6,
    line_gap: float = 1.08,
) -> int:
    draw = ImageDraw.Draw(canvas)
    size = int(getattr(font, "size", 64))
    line_h = int(size * line_gap)
    y = top
    for line in lines:
        tw, _ = _text_size(draw, line, font)
        x = (canvas.width - tw) // 2
        draw.text((x, y), line, font=font, fill=(*fill, 255), stroke_width=stroke, stroke_fill=(0, 0, 0, 230))
        y += line_h
    return y


def _split_headline(tokens: list[HeadlineToken]) -> tuple[list[str], list[str]]:
    """Separa gancho y titular sin reordenar las palabras."""
    words = [t.text for t in tokens]
    if not words:
        return [], []
    highlighted_idx = [i for i, tok in enumerate(tokens) if tok.highlighted]
    if highlighted_idx and len(highlighted_idx) < len(tokens):
        start, end = highlighted_idx[0], highlighted_idx[-1]
        # Si el resalte es un bloque continuo, úsalo de gancho y el resto de titular.
        if end - start + 1 == len(highlighted_idx):
            kicker = words[start : end + 1]
            banner = words[:start] + words[end + 1 :]
            if banner:
                return kicker, banner
    if len(words) <= 3:
        return words[:1], words
    return words[:3], words[3:]


def _vertical_gradient(width: int, height: int, top: tuple[int, int, int], bot: tuple[int, int, int]) -> Image.Image:
    canvas = Image.new("RGBA", (width, height), (*bot, 255))
    draw = ImageDraw.Draw(canvas)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(int(top[i] * (1 - ratio) + bot[i] * ratio) for i in range(3))
        draw.line((0, y, width, y), fill=(*color, 255))
    return canvas


def _dark_studio_bg(width: int, height: int) -> Image.Image:
    canvas = _vertical_gradient(width, height, (16, 16, 18), (4, 4, 6))
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse((int(width * 0.08), int(height * 0.18), int(width * 0.92), int(height * 0.72)), fill=(40, 40, 48, 90))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(radius=80)))
    return canvas


def _fade_bottom(canvas: Image.Image, start_ratio: float = 0.52, strength: int = 230) -> None:
    width, height = canvas.size
    veil = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(veil)
    start = int(height * start_ratio)
    band = max(1, height - start)
    for y in range(start, height, 3):
        t = (y - start) / band
        draw.rectangle((0, y, width, y + 3), fill=(0, 0, 0, int(strength * t)))
    canvas.alpha_composite(veil)


def _place_logo(canvas: Image.Image, logo_path: Path | None) -> None:
    if logo_path is None or not logo_path.is_file():
        return
    try:
        logo = Image.open(logo_path).convert("RGBA")
    except Exception:
        return
    target = 86 if canvas.height > canvas.width else 72
    scale = target / max(1, logo.width)
    resized = logo.resize((target, max(20, int(logo.height * scale))), Image.Resampling.LANCZOS)
    canvas.alpha_composite(resized, (canvas.width - resized.width - 28, 28))


def _rounded_card(size: tuple[int, int], fill: tuple[int, int, int], radius: int = 36) -> Image.Image:
    card = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=(*fill, 255))
    return card


def _compose_face(
    photo: Image.Image,
    tokens: list[HeadlineToken],
    *,
    width: int,
    height: int,
    portrait: bool,
) -> Image.Image:
    framed = crop_face_window(photo, aspect=0.78 if portrait else 1.4)
    if portrait:
        # La vista 2:3 recorta arriba y abajo: cabeza y texto quedan dentro de la zona segura.
        canvas = _fit_cover(framed, width, height, focus=(0.50, 0.42)).filter(ImageFilter.GaussianBlur(radius=18))
        shade = Image.new("RGBA", (width, height), (0, 0, 0, 120))
        canvas.alpha_composite(shade)
        face_top = _SAFE_TOP
        face_h = 1040
        face = _face_cover(photo, width, face_h)
        fade = Image.new("L", face.size, 255)
        fade_draw = ImageDraw.Draw(fade)
        for row in range(48):
            fade_draw.line((0, face_h - 48 + row, width, face_h - 48 + row), fill=int(255 * (1 - row / 47)))
        canvas.paste(face, (0, face_top), fade)
    else:
        canvas = _fit_cover(framed, width, height, focus=(0.50, 0.28), sharpen=True)
    _fade_bottom(canvas, 0.50 if portrait else 0.42, 240)
    words = [t.text for t in tokens]
    highlighted = {t.text for t in tokens if t.highlighted}
    draw = ImageDraw.Draw(canvas)
    max_w = int(width * 0.92)
    font, lines, size = _fit_lines(
        words,
        draw,
        max_width=max_w,
        max_lines=4 if portrait else 2,
        start_size=142 if portrait else 78,
        min_size=96 if portrait else 44,
    )
    line_h = int(size * 1.00)
    total_h = line_h * len(lines)
    bottom_limit = (_SAFE_BOTTOM if portrait else height - 48)
    y = bottom_limit - total_h - (8 if portrait else 0)
    y = max(face_top + face_h - 36 if portrait else int(height * 0.52), y)
    for line in lines:
        parts = line.split()
        widths = [_text_size(draw, part, font)[0] for part in parts]
        space = _text_size(draw, " ", font)[0]
        line_w = sum(widths) + space * max(0, len(parts) - 1)
        x = (width - line_w) // 2
        for part, tw in zip(parts, widths, strict=True):
            fill = _YELLOW if (not highlighted or part in highlighted) else (255, 255, 255)
            draw.text((x, y), part, font=font, fill=(*fill, 255), stroke_width=12, stroke_fill=(0, 0, 0, 240))
            x += tw + space
        y += line_h
    return canvas


def _compose_announce(
    photo: Image.Image,
    cutout: Image.Image | None,
    tokens: list[HeadlineToken],
    illustration: Image.Image | None,
    logo_path: Path | None,
    tool_brands: list[ToolBrand],
    *,
    width: int,
    height: int,
    portrait: bool,
    accent: tuple[int, int, int],
) -> Image.Image:
    del cutout, logo_path
    canvas = _dark_studio_bg(width, height)
    face_top = 0
    face_h = 0
    if portrait:
        face_top = _SAFE_TOP
        face_h = 700
        face = _face_cover(photo, width, face_h)
        canvas.paste(face, (0, face_top))
        veil = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        vdraw = ImageDraw.Draw(veil)
        fade_from = face_top + int(face_h * 0.62)
        fade_to = face_top + face_h
        for y in range(fade_from, fade_to):
            alpha = int(255 * (y - fade_from) / max(1, fade_to - fade_from))
            vdraw.line((0, y, width, y), fill=(6, 6, 8, alpha))
        canvas.alpha_composite(veil)
    else:
        face_w = int(width * 0.46)
        face = _fit_cover(photo, face_w, height, focus=(0.50, 0.28))
        canvas.paste(face, (0, 0))

    draw = ImageDraw.Draw(canvas)
    kicker_font = _thumb_font(48 if portrait else 42)
    kicker_text = "EN EL VIDEO"
    kw, kh = _text_size(draw, kicker_text, kicker_font)
    kicker_y = (face_top + face_h + 28) if portrait else int(height * 0.14)
    draw.text(
        ((width - kw) // 2 if portrait else int(width * 0.52), kicker_y),
        kicker_text,
        font=kicker_font,
        fill=(*_YELLOW, 255),
        stroke_width=6,
        stroke_fill=(0, 0, 0, 230),
    )

    banner_words = [t.text for t in tokens]
    max_banner_w = int(width * (0.90 if portrait else 0.46))
    font, lines, size = _fit_lines(
        banner_words,
        draw,
        max_width=max_banner_w - 56,
        max_lines=3 if portrait else 2,
        start_size=46 if portrait else 36,
        min_size=28,
    )
    line_h = int(size * 1.12)
    text_h = line_h * len(lines)
    banner_w = min(max_banner_w, max(_text_size(draw, line, font)[0] for line in lines) + 64)
    banner_h = text_h + 32
    banner_x = (width - banner_w) // 2 if portrait else int(width * 0.52)
    banner_y = kicker_y + kh + 22
    draw.rounded_rectangle(
        (banner_x, banner_y, banner_x + banner_w, banner_y + banner_h),
        radius=18,
        fill=(255, 255, 255, 255),
    )
    ty = banner_y + 14
    for line in lines:
        tw, _ = _text_size(draw, line, font)
        draw.text((banner_x + (banner_w - tw) // 2, ty), line, font=font, fill=(*_INK, 255))
        ty += line_h

    brands = list(tool_brands[:3]) or [
        ToolBrand("CURSOR", (18, 18, 20), (255, 255, 255), "cursor"),
        ToolBrand("VS CODE", (0, 122, 204), (255, 255, 255), "vscode"),
    ]
    del illustration
    gap = 18
    count = max(1, len(brands))
    card = (
        max(180, (int(width * 0.92) - gap * (count - 1)) // count)
        if portrait
        else (150 if count >= 3 else 168)
    )
    total_cards = card * count + gap * (count - 1)
    if total_cards > int(width * 0.94):
        card = max(140, (int(width * 0.94) - gap * (count - 1)) // count)
        total_cards = card * count + gap * (count - 1)
    cards_y = banner_y + banner_h + (28 if portrait else 24)
    # Tarjetas casi cuadradas: el icono y el nombre quedan juntos, como en la referencia.
    card_h = card if portrait else card
    max_cards_y = (_SAFE_BOTTOM - card_h - 28) if portrait else height - card - 36
    cards_y = min(cards_y, max_cards_y)
    left = (width - total_cards) // 2 if portrait else int(width * 0.50)
    for idx, brand in enumerate(brands):
        x = left + idx * (card + gap)
        draw.rounded_rectangle(
            (x - 7, cards_y - 7, x + card + 7, cards_y + card_h + 7),
            radius=34,
            outline=(*accent, 255),
            width=7,
        )
        canvas.alpha_composite(render_tool_card(brand, card, card_h), (x, cards_y))

    return canvas


def _compose_impact(
    photo: Image.Image,
    tokens: list[HeadlineToken],
    scene: Image.Image | None,
    *,
    width: int,
    height: int,
    portrait: bool,
    accent: tuple[int, int, int],
) -> Image.Image:
    canvas = _dark_studio_bg(width, height)
    draw = ImageDraw.Draw(canvas)

    if portrait:
        face_w, face_h = 400, 332
        face_y = _SAFE_TOP
        face = _face_cover(photo, face_w, face_h)
        mask = Image.new("L", face.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, face.width - 1, face.height - 1), radius=28, fill=255)
        canvas.paste(face, ((width - face_w) // 2, face_y), mask)
    else:
        face = _fit_cover(photo, int(width * 0.32), int(height * 0.70), focus=(0.50, 0.26))
        canvas.paste(face, (36, int(height * 0.15)))
        face_y = int(height * 0.15)
        face_h = int(height * 0.70)

    words = [t.text for t in tokens]
    highlighted = {t.text for t in tokens if t.highlighted}
    text_cx = width // 2 if portrait else int(width * 0.68)
    max_w = int(width * (0.90 if portrait else 0.52))
    font, lines, size = _fit_lines(
        words,
        draw,
        max_width=max_w,
        max_lines=3,
        start_size=92 if portrait else 52,
        min_size=56 if portrait else 32,
    )
    line_h = int(size * 1.04)
    y = (face_y + face_h + 26) if portrait else int(height * 0.16)
    accent_line = accent if accent != (250, 204, 21) else _LIME
    for line in lines:
        parts = line.split()
        widths = [_text_size(draw, part, font)[0] for part in parts]
        space = _text_size(draw, " ", font)[0]
        line_w = sum(widths) + space * max(0, len(parts) - 1)
        x = text_cx - line_w // 2
        for part, tw in zip(parts, widths, strict=True):
            fill = _YELLOW if part in highlighted else (255, 255, 255)
            if not highlighted and line == lines[-1] and len(lines) > 1:
                fill = accent_line
            draw.text((x, y), part, font=font, fill=(*fill, 255), stroke_width=5, stroke_fill=(0, 0, 0, 220))
            x += tw + space
        y += line_h

    if scene is not None:
        code = crop_code_panel(scene)
        panel_w = int(width * (0.94 if portrait else 0.52))
        panel_top = (y + 18) if portrait else int(height * 0.50)
        if portrait:
            # El panel arranca bajo el titular y el código entra entero, sin recortar pestañas.
            fitted = _fit_code_panel(code, panel_w, _SAFE_BOTTOM - 16 - panel_top)
            panel_h = fitted.height
        else:
            panel_h = int(height * 0.42)
            fitted = _fit_contain_box(code, panel_w, panel_h, (18, 18, 20))
        mask = Image.new("L", fitted.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, fitted.width - 1, fitted.height - 1), radius=24, fill=255)
        px = (width - panel_w) // 2 if portrait else int(width * 0.44)
        canvas.paste(fitted, (px, panel_top), mask)
    return canvas


def _compose_graphic(
    photo: Image.Image,
    cutout: Image.Image | None,
    tokens: list[HeadlineToken],
    illustration: Image.Image | None,
    logo_path: Path | None,
    *,
    width: int,
    height: int,
    portrait: bool,
) -> Image.Image:
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    draw = ImageDraw.Draw(canvas)
    words = [t.text for t in tokens]
    highlighted = {t.text for t in tokens if t.highlighted}

    tag_font = _thumb_font(28 if portrait else 24, black=False)
    tag = "NUEVO"
    tw, th = _text_size(draw, tag, tag_font)
    tag_x, tag_y = (48 if portrait else 56), (_SAFE_TOP if portrait else 48)
    draw.rounded_rectangle((tag_x, tag_y, tag_x + tw + 28, tag_y + th + 16), radius=8, fill=(255, 255, 255, 255))
    draw.text((tag_x + 14, tag_y + 6), tag, font=tag_font, fill=(*_INK, 255))

    max_w = int(width * (0.90 if portrait else 0.52))
    font, lines, size = _fit_lines(
        words,
        draw,
        max_width=max_w,
        max_lines=4 if portrait else 3,
        start_size=88 if portrait else 58,
        min_size=52 if portrait else 34,
    )
    line_h = int(size * (1.08 if portrait else 1.02))
    y = tag_y + th + 22
    text_left = tag_x
    for line in lines:
        parts = line.split()
        x = text_left if not portrait else (width - _text_size(draw, line, font)[0]) // 2
        if portrait:
            # Centra la línea completa; colorea por palabra.
            widths = [_text_size(draw, part, font)[0] for part in parts]
            space = _text_size(draw, " ", font)[0]
            line_w = sum(widths) + space * max(0, len(parts) - 1)
            x = (width - line_w) // 2
            for part, pw in zip(parts, widths, strict=True):
                fill = _ORANGE if part in highlighted else (255, 255, 255)
                draw.text((x, y), part, font=font, fill=(*fill, 255))
                x += pw + space
        else:
            for part in parts:
                fill = _ORANGE if part in highlighted else (255, 255, 255)
                pw, _ = _text_size(draw, part, font)
                draw.text((x, y), part, font=font, fill=(*fill, 255))
                x += pw + _text_size(draw, " ", font)[0]
        y += line_h

    card_w = int(width * (0.82 if portrait else 0.34))
    card_h = int(card_w * 0.52)
    card_x = (width - card_w) // 2 if portrait else int(width * 0.58)
    card_y = (y + 28) if portrait else int(height * 0.28)
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(card)
    cdraw.rounded_rectangle((0, 0, card_w - 1, int(card_h * 0.86)), radius=28, fill=(236, 236, 238, 255))
    tear = [
        (0, int(card_h * 0.78)),
        (int(card_w * 0.18), int(card_h * 0.88)),
        (int(card_w * 0.36), int(card_h * 0.76)),
        (int(card_w * 0.55), int(card_h * 0.90)),
        (int(card_w * 0.74), int(card_h * 0.78)),
        (card_w, int(card_h * 0.86)),
        (card_w, card_h),
        (0, card_h),
    ]
    cdraw.polygon(tear, fill=(28, 28, 32, 255))
    canvas.alpha_composite(card, (card_x, card_y))

    art = illustration
    if art is None and logo_path is not None and logo_path.is_file():
        try:
            art = Image.open(logo_path).convert("RGBA")
        except Exception:
            art = None
    if art is not None:
        fitted = _fit_contain(art, int(card_w * 0.58), int(card_h * 0.52))
        canvas.alpha_composite(
            fitted,
            (card_x + (card_w - fitted.width) // 2, card_y + int(card_h * 0.10)),
        )

    del cutout
    if portrait:
        py = card_y + card_h + 16
        ph = max(280, _SAFE_BOTTOM - 28 - py)
        pw = int(width * 0.88)
    else:
        pw = int(width * 0.32)
        ph = int(pw * 0.78)
        py = (height - ph) // 2 + 40
    portrait_photo = _face_cover(photo, pw, ph)
    mask = Image.new("L", portrait_photo.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, portrait_photo.width - 1, portrait_photo.height - 1),
        radius=28,
        fill=255,
    )
    px = (width - pw) // 2 if portrait else int(width * 0.08)
    canvas.paste(portrait_photo, (px, py), mask)
    return canvas


def _place_illustration(
    canvas: Image.Image,
    illustration: Image.Image,
    *,
    position: IllustrationPosition,
    scale_pct: int,
    width: int,
    height: int,
) -> None:
    rgba = illustration.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox is not None:
        rgba = rgba.crop(bbox)
    pct = max(10, min(48, int(scale_pct)))
    target_w = int(width * pct / 100)
    scale = min(target_w / max(1, rgba.width), (height * 0.28) / max(1, rgba.height))
    nw, nh = max(24, int(rgba.width * scale)), max(24, int(rgba.height * scale))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    margin = 44
    coords: dict[IllustrationPosition, tuple[int, int]] = {
        "top_left": (margin, margin),
        "bottom_left": (margin, height - nh - margin),
        "top_right": (width - nw - margin, margin),
        "bottom_right": (width - nw - margin, height - nh - margin),
        "center_left": (margin + 20, (height - nh) // 2 + 40),
    }
    x, y = coords.get(position, coords["bottom_left"])
    canvas.alpha_composite(resized, (x, y))


def compose_thumbnail(
    *,
    subject_image: Image.Image,
    output_path: Path,
    headline: str,
    template: ThumbnailTemplate = "split_highlight",
    font_family: str = "DejaVu Sans",
    primary_color: str = "#10B981",
    accent_color: str = "#F59E0B",
    subject_is_cutout: bool = True,
    illustration_image: Image.Image | None = None,
    illustration_position: IllustrationPosition = "bottom_left",
    illustration_scale_pct: int = 24,
    logo_path: Path | None = None,
    orientation: ThumbnailOrientation = "landscape",
    background_image: Image.Image | None = None,
    presenter_cutout: Image.Image | None = None,
    scene_image: Image.Image | None = None,
    tool_brands: list[ToolBrand] | None = None,
) -> Path:
    """Compone la miniatura final (1280x720 o 1080x1920) en PNG y la guarda en `output_path`."""
    del font_family  # Las miniaturas usan Montserrat Black para el look de las referencias.
    width, height = resolve_thumb_size(orientation)
    portrait = orientation == "portrait"
    accent_rgb = _hex_rgb(accent_color, (250, 204, 21))
    primary_rgb = _hex_rgb(primary_color, (16, 185, 129))
    tokens = parse_headline_tokens(headline)
    photo = subject_image.convert("RGBA")
    cutout = presenter_cutout
    if cutout is None and subject_is_cutout:
        cutout = photo

    if template == "alert_banner":
        canvas = _compose_announce(
            photo,
            cutout,
            tokens,
            illustration_image,
            logo_path,
            tool_brands or [],
            width=width,
            height=height,
            portrait=portrait,
            accent=accent_rgb if accent_rgb != (250, 204, 21) else primary_rgb,
        )
    elif template == "clean_center":
        canvas = _compose_impact(
            photo,
            tokens,
            scene_image,
            width=width,
            height=height,
            portrait=portrait,
            accent=accent_rgb,
        )
    elif template == "frame_classic":
        canvas = _compose_graphic(
            photo,
            cutout,
            tokens,
            illustration_image,
            logo_path,
            width=width,
            height=height,
            portrait=portrait,
        )
    else:
        canvas = _compose_face(photo, tokens, width=width, height=height, portrait=portrait)

    if illustration_image is not None and template not in {"alert_banner", "frame_classic"}:
        _place_illustration(
            canvas,
            illustration_image,
            position=illustration_position,
            scale_pct=illustration_scale_pct,
            width=width,
            height=height,
        )

    if background_image is not None and template == "frame_classic":
        # El fondo de escena solo aporta ambiente muy oscuro detrás de la tarjeta.
        scene = _fit_cover(background_image, width, height)
        veil = Image.new("RGBA", (width, height), (0, 0, 0, 175))
        scene.alpha_composite(veil)
        canvas = Image.alpha_composite(scene, canvas)

    if template != "frame_classic":
        _place_logo(canvas, logo_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, format="PNG", optimize=True)
    return output_path
