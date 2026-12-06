"""Cliente MCP (stdio) para el servidor local de MakeMyClip.

El servidor se lanza como proceso hijo (`npx -y @makemyclip/editor mcp`), por lo que
no tiene URL: el backend habla con él por stdin/stdout durante cada transcripción.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from app.agent.tools.base import Sentence, ToolError
from app.core.config import Settings


class MakeMyClipClient:
    """Transcribe un video usando las herramientas de timeline del servidor MCP."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        # MakeMyClip trabaja sobre un único timeline "main": serializamos las ejecuciones.
        self._lock = asyncio.Lock()

    async def transcribe(self, media_path: Path, clip_id: str, language: str) -> list[Sentence]:
        workspace = self._settings.mcp_workspace
        media = media_path.resolve()
        if not media.is_relative_to(workspace):
            raise ToolError(f"El video debe estar dentro del workspace de MakeMyClip: {workspace}")

        async with (
            self._lock,
            stdio_client(self._server_params()) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            try:
                add_verb = {"verb": "add_media", "id": clip_id, "path": str(media), "startSec": 0}
                await self._call(session, "timeline_edit", {"verbs": [add_verb]})
                sentences = await self._read_all_sentences(session, clip_id, language)
            finally:
                await self._remove_clip(session, clip_id)

        return [Sentence(start=s.start, end=s.end, text=s.text) for s in sentences]

    async def _read_all_sentences(
        self,
        session: ClientSession,
        clip_id: str,
        language: str,
    ) -> list[Sentence]:
        collected: list[Sentence] = []
        from_sec: float | None = None
        while True:
            args: dict[str, Any] = {"clipId": clip_id, "view": "sentences", "language": language}
            if from_sec is not None:
                args["fromSec"] = from_sec
            data = await self._call(session, "timeline_transcript", args)
            for item in data.get("sentences", []):
                collected.append(
                    Sentence(
                        start=float(item["startSec"]),
                        end=float(item["endSec"]),
                        text=str(item["text"]).strip(),
                    )
                )
            next_from = data.get("nextFromSec")
            if next_from is None or (from_sec is not None and next_from <= from_sec):
                return collected
            from_sec = float(next_from)

    async def _remove_clip(self, session: ClientSession, clip_id: str) -> None:
        try:
            await self._call(session, "timeline_edit", {"verbs": [{"verb": "remove", "clipId": clip_id}]})
        except Exception:
            # La limpieza es best-effort: no debe ocultar el error real de la transcripción.
            return

    def _server_params(self) -> StdioServerParameters:
        command = self._settings.makemyclip_mcp_command
        env = dict(os.environ)
        if Path(command).is_absolute():
            # Node 22 debe ser el primero en PATH para que npx y sus hijos lo usen.
            env["PATH"] = f"{Path(command).parent}{os.pathsep}{env.get('PATH', '')}"
        env["MAKEMYCLIP_WORKSPACE"] = str(self._settings.mcp_workspace)
        if self._settings.makemyclip_whisper_path:
            env["MAKEMYCLIP_WHISPER_PATH"] = self._settings.makemyclip_whisper_path
        if self._settings.makemyclip_whisper_model:
            env["MAKEMYCLIP_WHISPER_MODEL"] = self._settings.makemyclip_whisper_model
        if self._settings.makemyclip_ffmpeg_path:
            env["MAKEMYCLIP_FFMPEG_PATH"] = self._settings.makemyclip_ffmpeg_path
        return StdioServerParameters(
            command=command,
            args=self._settings.mcp_args,
            env=env,
        )

    @staticmethod
    async def _call(session: ClientSession, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await session.call_tool(name, arguments)
        text = "".join(item.text for item in result.content if isinstance(item, TextContent))
        try:
            data: dict[str, Any] = json.loads(text) if text else {}
        except json.JSONDecodeError:
            data = {"raw": text}
        if result.is_error or "error" in data:
            raise ToolError(str(data.get("error") or text or f"{name} falló"))
        return data
