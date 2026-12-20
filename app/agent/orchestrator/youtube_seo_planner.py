"""Planificador OpenAI para metadatos SEO de publicación en YouTube."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from openai import AsyncOpenAI

from app.agent.tools.base import ToolError

ShareFormat = Literal["shorts", "video"]

SYSTEM_PROMPT = (
    "Eres un experto en SEO de YouTube en español (LATAM/ES). "
    "Generas metadatos para maximizar búsquedas y CTR sin clickbait engañoso. "
    "Devuelve SOLO un objeto JSON con exactamente estas claves: "
    '{"title": string, "description": string, "tags": [string, ...]}. '
    "Reglas: title <= 100 caracteres, atractivo y con keywords naturales; "
    "description 2-4 párrafos cortos + CTA a suscribirse + 3-6 hashtags al final; "
    "tags entre 8 y 15 términos relevantes (sin #). "
    "Si el formato es shorts, el título debe ser más corto y punchy. "
    "No inventes timestamps de capítulos: si te pasan un bloque de minutos clave, "
    "inclúyelo tal cual al final de la descripción antes de los hashtags."
)


@dataclass(frozen=True, slots=True)
class YouTubeSeoDraft:
    title: str
    description: str
    tags: list[str]


class YouTubeSeoPlanner(Protocol):
    async def suggest(
        self,
        *,
        title: str,
        instructions: str,
        share_format: ShareFormat,
        platform: str,
        kind: str,
        duration_sec: float,
        segment_titles: list[str] | None = None,
        chapters_block: str = "",
    ) -> YouTubeSeoDraft: ...


class OpenAIYouTubeSeoPlanner:
    """Usa OpenAI JSON mode para título, descripción y tags SEO."""

    def __init__(self, api_key: str, model: str, client: AsyncOpenAI | None = None) -> None:
        self._model = model
        if client is not None:
            self._client: AsyncOpenAI | None = client
        else:
            self._client = AsyncOpenAI(api_key=api_key) if api_key else None

    async def suggest(
        self,
        *,
        title: str,
        instructions: str,
        share_format: ShareFormat,
        platform: str,
        kind: str,
        duration_sec: float,
        segment_titles: list[str] | None = None,
        chapters_block: str = "",
    ) -> YouTubeSeoDraft:
        if self._client is None:
            raise ToolError("Falta OPENAI_API_KEY en .env para generar metadatos SEO de YouTube")

        chapters_text = ""
        if segment_titles:
            chapters_text = "\nCapítulos/segmentos:\n- " + "\n- ".join(segment_titles[:20])
        chapters_raw = f"\n\nBloque de minutos clave (copiar tal cual):\n{chapters_block}" if chapters_block else ""
        user_prompt = (
            f"Formato de publicación: {share_format}\n"
            f"Plataforma del render: {platform}\n"
            f"Tipo de render: {kind}\n"
            f"Duración aprox (segundos): {int(duration_sec)}\n"
            f"Título actual del clip: {title}\n"
            f"Instrucciones del creador: {instructions}{chapters_text}{chapters_raw}\n\n"
            "Genera title, description y tags optimizados para SEO en YouTube."
        )

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.55,
            )
        except Exception as exc:
            raise ToolError(f"OpenAI rechazó la solicitud SEO: {exc}") from exc

        content = response.choices[0].message.content or ""
        return self._parse(content, chapters_block=chapters_block, share_format=share_format)

    @staticmethod
    def _parse(content: str, *, chapters_block: str, share_format: ShareFormat) -> YouTubeSeoDraft:
        try:
            data: dict[str, Any] = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ToolError("El agente no devolvió JSON válido para SEO de YouTube") from exc

        title = str(data.get("title") or "").strip()[:100]
        description = str(data.get("description") or "").strip()
        raw_tags = data.get("tags", [])
        tags: list[str] = []
        if isinstance(raw_tags, list):
            for item in raw_tags:
                tag = str(item).strip().lstrip("#")[:30]
                if tag and tag.lower() not in {t.lower() for t in tags}:
                    tags.append(tag)
            tags = tags[:15]
        if not title:
            raise ToolError("El agente no devolvió un título útil")
        if not description:
            raise ToolError("El agente no devolvió una descripción útil")
        if chapters_block and chapters_block not in description:
            description = f"{description.rstrip()}\n\n{chapters_block}"
        if share_format == "shorts" and "#shorts" not in description.lower():
            description = f"{description.rstrip()}\n\n#Shorts"
        if len(tags) < 5:
            # Completa con keywords básicas si el modelo devolvió pocas.
            for fallback in ("youtube", "tutorial", "curso", "aprendizaje", "tips"):
                if fallback not in {t.lower() for t in tags}:
                    tags.append(fallback)
                if len(tags) >= 8:
                    break
        return YouTubeSeoDraft(title=title, description=description[:5000], tags=tags)
