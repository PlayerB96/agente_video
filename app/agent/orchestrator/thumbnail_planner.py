"""Planificador opcional con OpenAI para sugerir titulares cortos de miniatura con *resalte*."""

import json
from typing import Any, Protocol

from openai import AsyncOpenAI

from app.agent.tools.base import ToolError

SYSTEM_PROMPT = (
    "Eres un estratega de YouTube especializado en miniaturas de alto CTR para cursos y videos técnicos. "
    "Recibes el título del video, las instrucciones del creador y opcionalmente los capítulos. "
    "Devuelve SOLO un objeto JSON con la forma "
    '{"suggestions": [string, string, string]} '
    "con exactamente 3 opciones de titular MUY corto (2 a 5 palabras) en español y en mayúsculas, "
    "envolviendo entre asteriscos la palabra o par de palabras que deben llevar bloque de color, "
    "por ejemplo: 'LO *PRIMERO* QUE MIRO' o 'PHP *HACKEADO*'."
)


class ThumbnailPlanner(Protocol):
    async def suggest(
        self,
        *,
        title: str,
        instructions: str,
        segment_titles: list[str] | None = None,
    ) -> list[str]: ...


class OpenAIThumbnailPlanner:
    """Usa OpenAI JSON mode para proponer 3 titulares cortos de miniatura."""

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
        segment_titles: list[str] | None = None,
    ) -> list[str]:
        if self._client is None:
            raise ToolError("Falta OPENAI_API_KEY en .env para sugerir textos de miniatura")

        chapters_text = ""
        if segment_titles:
            chapters_text = "\nCapítulos del video:\n- " + "\n- ".join(segment_titles[:10])
        user_prompt = (
            f"Título del video: {title}\n"
            f"Instrucciones del creador: {instructions}{chapters_text}\n\n"
            "Propón 3 titulares de alto impacto para la miniatura."
        )

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.6,
            )
        except Exception as exc:
            raise ToolError(f"OpenAI rechazó la solicitud: {exc}") from exc

        content = response.choices[0].message.content or ""
        return self._parse(content)

    @staticmethod
    def _parse(content: str) -> list[str]:
        try:
            data: dict[str, Any] = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ToolError("El agente no devolvió JSON válido para las sugerencias") from exc

        raw = data.get("suggestions", [])
        if not isinstance(raw, list):
            raise ToolError("Formato de sugerencias inválido")
        cleaned = [str(item).strip()[:80] for item in raw if str(item).strip()][:3]
        if not cleaned:
            raise ToolError("El agente no devolvió sugerencias útiles")
        return cleaned
