"""Compositor de miniaturas YouTube (1280x720) con plantillas, sujeto recortado e ilustraciones."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter

from app.agent.tools.youtube_card import _hex_rgb, _resolve_font

THUMB_W = 1280
THUMB_H = 720

ThumbnailTemplate = Literal["split_highlight", "alert_banner", "clean_center", "frame_classic"]
IllustrationPosition = Literal["top_left", "bottom_left", "top_right", "bottom_right", "center_left"]

TEMPLATE_META: dict[ThumbnailTemplate, dict[str, str]] = {
    "split_highlight": {
        "label": "Impacto dividido",
        "description": "Titular grande a la izquierda con bloque resaltado y tu persona recortada a la derecha.",
    },
    "alert_banner": {
        "label": "Alerta / Impacto",
        "description": "Bloque rojo de alto contraste, espacio para ilustración y sujeto recortado a la derecha.",
    },
    "clean_center": {
        "label": "Foco central",
        "description": "Sujeto recortado en primer plano con resplandor de marca y titular gigante.",
    },
    "frame_classic": {
        "label": "Fotograma clásico",
        "description": "Fotograma completo del video con viñeta oscura lateral y titular grande.",
    },
}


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


def _wrap_tokens(
    tokens: list[HeadlineToken],
    draw: ImageDraw.ImageDraw,
    font: object,
    max_width: int,
    max_lines: int = 3,
) -> list[list[HeadlineToken]]:
    lines: list[list[HeadlineToken]] = []
    current: list[HeadlineToken] = []
    for tok in tokens:
        candidate = [*current, tok]
        text = " ".join(t.text for t in candidate)
        bbox = draw.textbbox((0, 0), text, font=font)  # type: ignore[arg-type]
        if current and (bbox[2] - bbox[0]) > max_width and len(lines) < max_lines - 1:
            lines.append(current)
            current = [tok]
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines[:max_lines]


def _make_dark_graphic_bg(
    primary_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    *,
    template: ThumbnailTemplate,
) -> Image.Image:
    """Genera un fondo gráfico oscuro con degradado, resplandor lateral y rejilla sutil."""
    canvas = Image.new("RGBA", (THUMB_W, THUMB_H), (10, 12, 16, 255))
    draw = ImageDraw.Draw(canvas)

    # Degradado vertical suave.
    top_rgb = (18, 22, 30) if template != "alert_banner" else (24, 10, 12)
    bot_rgb = (6, 8, 12)
    for y in range(0, THUMB_H, 4):
        ratio = y / THUMB_H
        r = int(top_rgb[0] * (1 - ratio) + bot_rgb[0] * ratio)
        g = int(top_rgb[1] * (1 - ratio) + bot_rgb[1] * ratio)
        b = int(top_rgb[2] * (1 - ratio) + bot_rgb[2] * ratio)
        draw.rectangle((0, y, THUMB_W, y + 4), fill=(r, g, b, 255))

    # Rejilla tecnológica sutil.
    grid_color = (255, 255, 255, 14)
    for x in range(0, THUMB_W, 48):
        draw.line((x, 0, x, THUMB_H), fill=grid_color, width=1)
    for y in range(0, THUMB_H, 48):
        draw.line((0, y, THUMB_W, y), fill=grid_color, width=1)

    # Resplandor detrás de la zona del sujeto.
    glow = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    glow_rgb = accent_rgb if template == "alert_banner" else primary_rgb
    if template == "clean_center":
        gdraw.ellipse((300, 40, 980, 720), fill=(*glow_rgb, 115))
    else:
        gdraw.ellipse((620, 40, 1280, 700), fill=(*glow_rgb, 110))
        gdraw.ellipse((-120, 380, 520, 860), fill=(*accent_rgb, 65))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=95))
    canvas.alpha_composite(glow)
    return canvas


def _fit_cover(img: Image.Image, width: int, height: int) -> Image.Image:
    src = img.convert("RGBA")
    scale = max(width / src.width, height / src.height)
    nw, nh = max(1, int(src.width * scale)), max(1, int(src.height * scale))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - width) // 2
    top = (nh - height) // 2
    return resized.crop((left, top, left + width, top + height))


def _place_subject_cutout(
    canvas: Image.Image,
    subject: Image.Image,
    *,
    template: ThumbnailTemplate,
    rim_rgb: tuple[int, int, int],
) -> None:
    """Escala el sujeto recortado, le añade un resplandor/contorno suave y lo pega en la composición."""
    rgba = subject.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox is not None:
        rgba = rgba.crop(bbox)

    target_h = int(THUMB_H * (0.94 if template != "clean_center" else 0.90))
    max_w = int(THUMB_W * (0.52 if template != "clean_center" else 0.62))
    scale = min(target_h / max(1, rgba.height), max_w / max(1, rgba.width))
    nw, nh = max(1, int(rgba.width * scale)), max(1, int(rgba.height * scale))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)

    pos_x = (THUMB_W - nw) // 2 if template == "clean_center" else THUMB_W - nw - 28
    pos_y = THUMB_H - nh

    # Halo suave alrededor de la silueta para separarla del fondo oscuro.
    alpha = resized.getchannel("A")
    rim_layer = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    silhouette = Image.new("RGBA", (nw, nh), (*rim_rgb, 180))
    silhouette.putalpha(alpha)
    rim_layer.paste(silhouette, (pos_x, pos_y))
    rim_layer = rim_layer.filter(ImageFilter.GaussianBlur(radius=18))
    canvas.alpha_composite(rim_layer)

    canvas.alpha_composite(resized, (pos_x, pos_y))


def _place_illustration(
    canvas: Image.Image,
    illustration: Image.Image,
    *,
    position: IllustrationPosition,
    scale_pct: int,
) -> None:
    rgba = illustration.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox is not None:
        rgba = rgba.crop(bbox)

    pct = max(10, min(48, int(scale_pct)))
    target_w = int(THUMB_W * pct / 100)
    scale = min(target_w / max(1, rgba.width), (THUMB_H * 0.45) / max(1, rgba.height))
    nw, nh = max(24, int(rgba.width * scale)), max(24, int(rgba.height * scale))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)

    margin = 44
    coords: dict[IllustrationPosition, tuple[int, int]] = {
        "top_left": (margin, margin),
        "bottom_left": (margin, THUMB_H - nh - margin),
        "top_right": (THUMB_W - nw - margin, margin),
        "bottom_right": (THUMB_W - nw - margin, THUMB_H - nh - margin),
        "center_left": (margin + 20, (THUMB_H - nh) // 2 + 40),
    }
    x, y = coords.get(position, coords["bottom_left"])

    # Sombra ligera para que destaque sobre cualquier fondo.
    shadow = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    dark = Image.new("RGBA", (nw, nh), (0, 0, 0, 150))
    dark.putalpha(resized.getchannel("A"))
    shadow.paste(dark, (x + 6, y + 8))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
    canvas.alpha_composite(shadow)
    canvas.alpha_composite(resized, (x, y))


def _place_brand_logo(canvas: Image.Image, logo_path: Path | None) -> None:
    if logo_path is None or not logo_path.is_file():
        return
    try:
        logo = Image.open(logo_path).convert("RGBA")
    except Exception:
        return
    target_w = 112
    scale = target_w / max(1, logo.width)
    nw, nh = target_w, max(24, int(logo.height * scale))
    resized = logo.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(resized, (THUMB_W - nw - 32, 26))


def _draw_headline(
    canvas: Image.Image,
    tokens: list[HeadlineToken],
    *,
    font_family: str,
    highlight_rgb: tuple[int, int, int],
    template: ThumbnailTemplate,
) -> None:
    if not tokens:
        return

    draw = ImageDraw.Draw(canvas)
    max_text_w = 720 if template != "clean_center" else 1080
    base_size = 98 if template != "clean_center" else 92

    # Ajusta el tamaño de fuente si el titular es largo para evitar desbordes.
    font = _resolve_font(font_family, base_size, bold=True)
    lines = _wrap_tokens(tokens, draw, font, max_text_w, max_lines=3)
    while base_size > 58:
        widest = max(
            (draw.textbbox((0, 0), " ".join(t.text for t in line), font=font)[2] for line in lines),
            default=0,
        )
        if widest <= max_text_w:
            break
        base_size -= 6
        font = _resolve_font(font_family, base_size, bold=True)
        lines = _wrap_tokens(tokens, draw, font, max_text_w, max_lines=3)

    line_h = int(base_size * 1.18)
    total_h = line_h * len(lines)
    if template == "clean_center":
        start_y = THUMB_H - total_h - 48
    elif template == "alert_banner":
        start_y = max(56, (THUMB_H - total_h) // 2 - 20)
    else:
        start_y = 72

    # Contraste del texto sobre el bloque resaltado.
    lum = 0.299 * highlight_rgb[0] + 0.587 * highlight_rgb[1] + 0.114 * highlight_rgb[2]
    hl_text_rgb = (12, 12, 14, 255) if lum > 145 else (255, 255, 255, 255)

    for line_idx, line in enumerate(lines):
        y = start_y + line_idx * line_h
        full_text = " ".join(t.text for t in line)
        line_w = draw.textbbox((0, 0), full_text, font=font)[2]
        x_cursor = (THUMB_W - line_w) // 2 if template == "clean_center" else 56

        # Si toda la línea está resaltada, dibuja un bloque continuo estilo banner.
        all_highlighted = all(t.highlighted for t in line)
        if all_highlighted:
            pad_x, pad_y = 22, 10
            box = (x_cursor - pad_x, y - pad_y, x_cursor + line_w + pad_x, y + base_size + pad_y)
            draw.rounded_rectangle(box, radius=14, fill=(*highlight_rgb, 245))
            draw.text((x_cursor, y), full_text, font=font, fill=hl_text_rgb)
            continue

        space_w = int(draw.textbbox((0, 0), " ", font=font)[2] or (base_size * 0.28))
        for tok in line:
            tb = draw.textbbox((0, 0), tok.text, font=font)
            tw = tb[2] - tb[0]
            if tok.highlighted:
                pad_x, pad_y = 18, 8
                box = (x_cursor - pad_x, y - pad_y, x_cursor + tw + pad_x, y + base_size + pad_y)
                draw.rounded_rectangle(box, radius=12, fill=(*highlight_rgb, 245))
                draw.text((x_cursor, y), tok.text, font=font, fill=hl_text_rgb)
            else:
                draw.text((x_cursor + 5, y + 6), tok.text, font=font, fill=(0, 0, 0, 210))
                draw.text(
                    (x_cursor, y),
                    tok.text,
                    font=font,
                    fill=(255, 255, 255, 255),
                    stroke_width=4,
                    stroke_fill=(0, 0, 0, 235),
                )
            x_cursor += tw + space_w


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
) -> Path:
    """Compone la miniatura final en 1280x720 PNG y la guarda en `output_path`."""
    primary_rgb = _hex_rgb(primary_color, (16, 185, 129))
    default_accent = (239, 68, 68) if template == "alert_banner" else (250, 204, 21)
    accent_rgb = _hex_rgb(accent_color, default_accent)

    if template == "frame_classic" or not subject_is_cutout:
        canvas = _fit_cover(subject_image, THUMB_W, THUMB_H)
        # Viñeta lateral oscura para asegurar legibilidad del titular sobre el fotograma.
        vignette = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
        vdraw = ImageDraw.Draw(vignette)
        for x in range(0, int(THUMB_W * 0.72), 6):
            alpha = int(215 * (1 - x / (THUMB_W * 0.72)))
            vdraw.rectangle((x, 0, x + 6, THUMB_H), fill=(8, 10, 14, alpha))
        canvas.alpha_composite(vignette)
    else:
        canvas = _make_dark_graphic_bg(primary_rgb, accent_rgb, template=template)
        _place_subject_cutout(
            canvas,
            subject_image,
            template=template,
            rim_rgb=accent_rgb if template == "alert_banner" else primary_rgb,
        )

    if illustration_image is not None:
        _place_illustration(
            canvas,
            illustration_image,
            position=illustration_position,
            scale_pct=illustration_scale_pct,
        )

    tokens = parse_headline_tokens(headline)
    highlight_rgb = (239, 68, 68) if template == "alert_banner" else accent_rgb
    _draw_headline(
        canvas,
        tokens,
        font_family=font_family,
        highlight_rgb=highlight_rgb,
        template=template,
    )

    _place_brand_logo(canvas, logo_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, format="PNG", optimize=True)
    return output_path
