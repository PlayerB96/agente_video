"""Recorte de sujeto (Nivel 2) usando rembg sobre onnxruntime."""

import asyncio
from typing import Any, Protocol

from PIL import Image

from app.agent.tools.base import ToolError


class BackgroundRemover(Protocol):
    """Contrato para recortar el fondo de una imagen dejando el sujeto en RGBA."""

    async def remove(self, image: Image.Image) -> Image.Image: ...


class RembgRemover:
    """Recorta personas/sujetos en local con rembg (`u2net_human_seg`), cargando la sesión solo al usarse."""

    def __init__(self, model_name: str = "u2net_human_seg") -> None:
        self._model_name = model_name
        self._session: Any = None

    def _remove_sync(self, image: Image.Image) -> Image.Image:
        try:
            from rembg import new_session, remove
        except ImportError as exc:
            raise ToolError("Falta instalar rembg/onnxruntime para recortar el fondo") from exc

        if self._session is None:
            self._session = new_session(self._model_name)

        rgba = image.convert("RGBA")
        result = remove(
            rgba,
            session=self._session,
            alpha_matting=False,
            post_process_mask=True,
        )
        if not isinstance(result, Image.Image):
            raise ToolError("rembg devolvió un formato de imagen inesperado")
        return result.convert("RGBA")

    async def remove(self, image: Image.Image) -> Image.Image:
        return await asyncio.to_thread(self._remove_sync, image)
