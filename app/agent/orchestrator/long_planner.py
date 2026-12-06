"""Planificador de video largo: elige segmentos ordenados que forman un solo video editado."""

import json
from typing import Any

from openai import AsyncOpenAI

from app.agent.tools.base import ClipSpec, Sentence, ToolError

MAX_TRANSCRIPT_CHARS = 60_000
MIN_SEGMENT_SEC = 5.0
TOTAL_TOLERANCE = 0.15  # El total debe quedar dentro de +-15% del objetivo.

SYSTEM_PROMPT = (
    "Eres un editor de video profesional. Recibes la transcripción de un video largo (por ejemplo un curso), "
    "la duración objetivo total del video editado y las instrucciones del usuario. Debes elegir segmentos del "
    "video original que, unidos en orden cronológico, formen un video editado coherente con la duración objetivo. "
    "Devuelve SOLO un objeto JSON con la forma "
    '{"segments": [{"title": string, "start": number, "end": number}]}. '
    "Reglas: los segmentos deben estar en orden cronológico, no solaparse, empezar y terminar en límites de oración "
    "de la transcripción, y la suma de sus duraciones debe acercarse a la duración objetivo. Cada título debe ser "
    "breve y en el mismo idioma de la transcripción."
)


def normalize_segments(raw_items: list[Any], duration_sec: float) -> list[ClipSpec]:
    """Limpia la respuesta del modelo: ordena, recorta al largo del video y elimina solapes y segmentos cortos."""
    candidates: list[ClipSpec] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        try:
            start = max(0.0, float(item["start"]))
            end = min(duration_sec, float(item["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if end - start < MIN_SEGMENT_SEC:
            continue
        candidates.append(ClipSpec(title=str(item.get("title") or "Segmento")[:120], start=start, end=end))

    candidates.sort(key=lambda seg: seg.start)
    result: list[ClipSpec] = []
    last_end = -1.0
    for seg in candidates:
        if seg.start < last_end:
            # Se descarta el solape y se conserva el segmento anterior, que ya fue validado en orden.
            continue
        result.append(seg)
        last_end = seg.end
    return result


def total_duration(segments: list[ClipSpec]) -> float:
    return sum(seg.end - seg.start for seg in segments)


def is_within_tolerance(total_sec: float, target_sec: float) -> bool:
    return abs(total_sec - target_sec) <= target_sec * TOTAL_TOLERANCE


class OpenAILongFormPlanner:
    """Usa la API de OpenAI (JSON mode) para proponer segmentos de video largo."""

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
        target_sec: float,
        duration_sec: float,
    ) -> list[ClipSpec]:
        if self._client is None:
            raise ToolError("Falta OPENAI_API_KEY en .env para planificar el video largo")
        if not sentences:
            raise ToolError("La transcripción está vacía; no hay contenido para planificar")

        transcript = "\n".join(f"[{s.start:.2f}-{s.end:.2f}] {s.text}" for s in sentences)
        base_prompt = (
            f"Duración objetivo total del video editado: {target_sec / 60:.0f} minutos ({target_sec:.0f} segundos).\n"
            f"Duración del video original: {duration_sec:.2f} segundos.\n"
            f"Instrucciones: {instructions}\n\n"
            f"Transcripción:\n{transcript[:MAX_TRANSCRIPT_CHARS]}"
        )

        segments = await self._request(base_prompt, duration_sec)
        total = total_duration(segments)
        if not is_within_tolerance(total, target_sec):
            # Un reintento indicando el total real para que el modelo ajuste la selección.
            retry_prompt = (
                f"{base_prompt}\n\nTu respuesta anterior sumó {total / 60:.1f} minutos. "
                f"Ajusta los segmentos para que la suma quede cerca de {target_sec / 60:.0f} minutos."
            )
            segments = await self._request(retry_prompt, duration_sec)
            total = total_duration(segments)
            if not is_within_tolerance(total, target_sec):
                raise ToolError(
                    f"El agente propuso {total / 60:.1f} minutos y el objetivo es {target_sec / 60:.0f}. "
                    "Prueba con otra duración objetivo o instrucciones más específicas."
                )
        return segments

    async def _request(self, user_prompt: str, duration_sec: float) -> list[ClipSpec]:
        assert self._client is not None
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
        try:
            data: dict[str, Any] = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ToolError("El agente no devolvió JSON válido") from exc

        raw_items = data.get("segments", [])
        if not isinstance(raw_items, list):
            raise ToolError("El agente devolvió un formato de segmentos inválido")
        segments = normalize_segments(raw_items, duration_sec)
        if not segments:
            raise ToolError("El agente no propuso segmentos válidos para estas instrucciones")
        return segments
