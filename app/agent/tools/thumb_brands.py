"""Marcas y herramientas nombradas en el video, para las tarjetas de la miniatura."""

from __future__ import annotations

import re
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True, slots=True)
class ToolBrand:
    name: str
    fill: tuple[int, int, int]
    ink: tuple[int, int, int]
    key: str = ""


_BRANDS: tuple[tuple[ToolBrand, tuple[str, ...]], ...] = (
    (ToolBrand("CURSOR", (18, 18, 20), (255, 255, 255), "cursor"), ("cursor",)),
    (
        ToolBrand("VS CODE", (0, 122, 204), (255, 255, 255), "vscode"),
        (
            "vs code",
            "vscode",
            "visual studio code",
            "visual studio",
            "viso el estudo",
            "viso el estudio",
            "visual estudio",
            "vs estudio",
        ),
    ),
    (ToolBrand("CODEX", (16, 163, 127), (255, 255, 255), "codex"), ("codex", "codec")),
    (ToolBrand("CLAUDE", (217, 119, 87), (20, 16, 14), "claude"), ("claude",)),
    (ToolBrand("CHATGPT", (16, 163, 127), (255, 255, 255), "chatgpt"), ("chatgpt", "chat gpt")),
    (ToolBrand("OPENAI", (16, 163, 127), (255, 255, 255), "openai"), ("openai", "open ai")),
    (ToolBrand("GEMINI", (66, 133, 244), (255, 255, 255), "gemini"), ("gemini",)),
    (ToolBrand("GITHUB", (36, 41, 47), (255, 255, 255), "github"), ("github",)),
    (ToolBrand("PYTHON", (55, 118, 171), (255, 220, 90), "python"), ("python",)),
    (ToolBrand("PHP", (119, 123, 180), (255, 255, 255), "php"), ("php",)),
)

_VSCODE = ToolBrand("VS CODE", (0, 122, 204), (255, 255, 255), "vscode")


def detect_tool_brands(*texts: str, limit: int = 3) -> list[ToolBrand]:
    """Devuelve las herramientas mencionadas, en el orden en que aparecen."""
    blob = " ".join(texts).lower()
    blob = re.sub(r"[^a-z0-9áéíóúüñ+ ]+", " ", blob)
    found: list[ToolBrand] = []
    for brand, aliases in _BRANDS:
        if any(re.search(rf"\b{re.escape(alias)}\b", blob) for alias in aliases):
            found.append(brand)
        if len(found) >= limit:
            break
    # Cursor se usa dentro del mismo entorno que VS Code; si solo sale Cursor, se muestra también.
    if any(brand.key == "cursor" for brand in found) and not any(brand.key == "vscode" for brand in found):
        if len(found) >= limit:
            found = found[: limit - 1]
        found.append(_VSCODE)
    return found[:limit]


def _draw_mark(draw: ImageDraw.ImageDraw, brand: ToolBrand, size: int, card_h: int | None = None) -> None:
    cx, cy = size // 2, int((card_h or size) * 0.38)
    ink = (*brand.ink, 255)
    scale = max(1.0, size / 168)
    if brand.key == "cursor":
        points = [
            (-8, -28),
            (26, 4),
            (6, 8),
            (14, 30),
            (2, 34),
            (-6, 10),
            (-22, 22),
        ]
        draw.polygon([(cx + int(px * scale), cy + int(py * scale)) for px, py in points], fill=ink)
        return
    if brand.key == "vscode":
        stroke = max(5, int(size / 22))
        arm = int(28 * scale)
        draw.line(
            [(cx - arm, cy - int(18 * scale)), (cx - int(42 * scale), cy), (cx - arm, cy + int(18 * scale))],
            fill=ink,
            width=stroke,
        )
        draw.line(
            [(cx + arm, cy - int(18 * scale)), (cx + int(42 * scale), cy), (cx + arm, cy + int(18 * scale))],
            fill=ink,
            width=stroke,
        )
        draw.line(
            [(cx + int(10 * scale), cy - int(24 * scale)), (cx - int(10 * scale), cy + int(24 * scale))],
            fill=ink,
            width=stroke,
        )
        return
    # Marca genérica: iniciales dentro de un círculo.
    radius = int(size * 0.20)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=ink, width=max(4, size // 36))
    initials = "".join(part[0] for part in brand.name.split()[:2])
    from app.agent.tools.thumbnail import _thumb_font

    font = _thumb_font(max(22, size // 7))
    bbox = draw.textbbox((0, 0), initials, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((cx - tw / 2, cy - th / 2 - 2), initials, font=font, fill=ink)


def render_tool_card(brand: ToolBrand, size: int, height: int | None = None) -> Image.Image:
    card_h = size if height is None else max(size, height)
    card = Image.new("RGBA", (size, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((0, 0, size - 1, card_h - 1), radius=max(22, size // 8), fill=(*brand.fill, 255))
    _draw_mark(draw, brand, size, card_h)
    from app.agent.tools.thumbnail import _thumb_font

    font_size = max(20, size // 7 if len(brand.name) <= 6 else size // 9)
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont = _thumb_font(font_size)
    bbox = draw.textbbox((0, 0), brand.name, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    name_y = card_h - th - max(16, size // 12)
    draw.text(((size - tw) / 2, name_y), brand.name, font=font, fill=(*brand.ink, 255))
    return card
