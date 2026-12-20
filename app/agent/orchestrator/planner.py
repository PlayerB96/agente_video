"""Planificador del agente: GPT decide qué fragmentos cortar a partir de la transcripción."""

import json
from typing import Any

from openai import AsyncOpenAI

from app.agent.tools.base import ClipSpec, Sentence, ToolError
from app.agent.tools.presets import DEFAULT_PLATFORM, PLATFORMS, PlatformProfile

MAX_TRANSCRIPT_CHARS = 60_000
MIN_CLIP_SEC = 3.0

SYSTEM_PROMPT = (
    "Eres un editor de video profesional para creadores de cursos y redes sociales. Recibes una "
    "transcripción con marcas de tiempo en segundos, la plataforma destino y las instrucciones del "
    "usuario. Devuelve SOLO un objeto JSON con la forma "
    '{"clips": [{"title": string, "start": number, "end": number}]}. '
    "Cada clip debe empezar y terminar en límites de oración de la transcripción, respetar el rango "
    "de duración de la plataforma (sin superar la duración total del video) y tener un "
    "título atractivo en el mismo idioma de la transcripción. "
    "La duración máxima por clip es un límite DURO: end - start NUNCA puede superar max_sec."
)


def normalize_clips(
    raw_items: list[Any],
    *,
    max_clips: int,
    duration_sec: float,
    min_sec: float,
    max_sec: float,
) -> list[ClipSpec]:
    """Valida clips del modelo y fuerza el tope duro de duración de la plataforma.

    ``min_sec`` es objetivo blando (lo pide el prompt); el piso duro es ``MIN_CLIP_SEC``.
    """
    if min_sec < 0 or max_sec < 0:
        raise ValueError("min_sec y max_sec deben ser no negativos")
    hard_max = max(MIN_CLIP_SEC, float(max_sec))
    clips: list[ClipSpec] = []

    for item in raw_items[:max_clips]:
        if not isinstance(item, dict):
            continue
        try:
            start = max(0.0, float(item["start"]))
            end = min(duration_sec, float(item["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if end <= start:
            continue

        # Tope duro: recorta el final para no romper Shorts/Reels/TikTok al publicar.
        if end - start > hard_max:
            end = min(duration_sec, start + hard_max)

        if end - start < MIN_CLIP_SEC:
            continue

        clips.append(ClipSpec(title=str(item.get("title") or "Clip")[:120], start=start, end=end))

    return clips


class OpenAIClipPlanner:
    """Usa la API de OpenAI (JSON mode) para proponer clips a partir de la transcripción."""

    def __init__(self, api_key: str, model: str, client: AsyncOpenAI | None = None) -> None:
        self._model = model
        if client is not None:
            self._client: AsyncOpenAI | None = client
        else:
            self._client = AsyncOpenAI(api_key=api_key) if api_key else None

    async def plan(
        self,
        sentences: list[Sentence],
        instructions: str,
        max_clips: int,
        duration_sec: float,
        platform: PlatformProfile | None = None,
    ) -> list[ClipSpec]:
        if self._client is None:
            raise ToolError("Falta OPENAI_API_KEY en .env para planificar los clips")
        if not sentences:
            raise ToolError("La transcripción está vacía; no hay contenido para planificar")

        profile = platform or PLATFORMS[DEFAULT_PLATFORM]
        transcript = "\n".join(f"[{s.start:.2f}-{s.end:.2f}] {s.text}" for s in sentences)
        user_prompt = (
            f"Plataforma destino: {profile.label} ({profile.aspect_ratio}).\n"
            f"Duración por clip (OBLIGATORIA): entre {profile.min_sec} y {profile.max_sec} segundos.\n"
            f"Límite duro: ningún clip puede durar más de {profile.max_sec} segundos "
            f"(end - start <= {profile.max_sec}).\n"
            f"Estilo de plataforma: {profile.style_hint}\n"
            f"Duración total del video: {duration_sec:.2f} segundos.\n"
            f"Máximo de clips: {max_clips}.\n"
            f"Instrucciones: {instructions}\n\n"
            f"Transcripción:\n{transcript[:MAX_TRANSCRIPT_CHARS]}"
        )

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
        except Exception as exc:
            raise ToolError(f"OpenAI rechazó la solicitud: {exc}") from exc

        content = response.choices[0].message.content or ""
        return self._parse(content, max_clips, duration_sec, profile)

    @staticmethod
    def _parse(
        content: str,
        max_clips: int,
        duration_sec: float,
        platform: PlatformProfile | None = None,
    ) -> list[ClipSpec]:
        try:
            data: dict[str, Any] = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ToolError("El agente no devolvió JSON válido") from exc

        profile = platform or PLATFORMS[DEFAULT_PLATFORM]
        clips = normalize_clips(
            list(data.get("clips", [])),
            max_clips=max_clips,
            duration_sec=duration_sec,
            min_sec=profile.min_sec,
            max_sec=profile.max_sec,
        )

        if not clips:
            raise ToolError("El agente no propuso clips válidos para estas instrucciones")
        return clips
