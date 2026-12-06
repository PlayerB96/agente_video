"""Perfiles de plataforma y modos de encuadre para el planificador y el render."""

from dataclasses import dataclass
from typing import Literal

PlatformKey = Literal[
    "youtube_shorts",
    "tiktok",
    "instagram_reels",
    "youtube_landscape",
    "square",
]

FramingMode = Literal["blur_bg", "center_crop"]


@dataclass(frozen=True, slots=True)
class PlatformProfile:
    key: PlatformKey
    label: str
    aspect_ratio: str
    width: int
    height: int
    min_sec: int
    max_sec: int
    style_hint: str


PLATFORMS: dict[PlatformKey, PlatformProfile] = {
    "youtube_shorts": PlatformProfile(
        key="youtube_shorts",
        label="YouTube Shorts",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        min_sec=20,
        max_sec=58,
        style_hint="Prioriza un gancho fuerte en los primeros 3 segundos, ritmo ágil y cierre contundente.",
    ),
    "tiktok": PlatformProfile(
        key="tiktok",
        label="TikTok",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        min_sec=15,
        max_sec=55,
        style_hint="Prioriza frases directas, energía alta, momentos llamativos o divertidos que atrapen rápido.",
    ),
    "instagram_reels": PlatformProfile(
        key="instagram_reels",
        label="Instagram Reels",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        min_sec=15,
        max_sec=60,
        style_hint="Prioriza valor práctico inmediato, claridad y una sola idea bien redondeada.",
    ),
    "youtube_landscape": PlatformProfile(
        key="youtube_landscape",
        label="YouTube (16:9)",
        aspect_ratio="16:9",
        width=1920,
        height=1080,
        min_sec=45,
        max_sec=180,
        style_hint="Permite explicaciones completas con contexto para funcionar como segmento independiente.",
    ),
    "square": PlatformProfile(
        key="square",
        label="Cuadrado (1:1)",
        aspect_ratio="1:1",
        width=1080,
        height=1080,
        min_sec=20,
        max_sec=60,
        style_hint="Prioriza una idea clara y autocontenida ideal para feed de redes.",
    ),
}

DEFAULT_PLATFORM: PlatformKey = "youtube_shorts"
DEFAULT_FRAMING: FramingMode = "blur_bg"


def get_platform_profile(key: str) -> PlatformProfile:
    """Devuelve el perfil de plataforma o el perfil por defecto si no coincide."""
    for platform_key, profile in PLATFORMS.items():
        if platform_key == key:
            return profile
    return PLATFORMS[DEFAULT_PLATFORM]
