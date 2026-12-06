import asyncio
from pathlib import Path
from typing import Any

import yt_dlp

from app.agent.tools.base import ToolError

OUTPUT_NAME = "source.mp4"


class YtDlpDownloader:
    """Obtiene el video de una URL permitida y lo guarda como source.mp4."""

    async def download(self, url: str, target_dir: Path) -> Path:
        return await asyncio.to_thread(self._download_sync, url, target_dir)

    @staticmethod
    def _download_sync(url: str, target_dir: Path) -> Path:
        target_dir.mkdir(parents=True, exist_ok=True)
        options: dict[str, Any] = {
            "format": "bv*[ext=mp4][height<=1080]+ba[ext=m4a]/b[ext=mp4]/b",
            "merge_output_format": "mp4",
            "outtmpl": str(target_dir / "source.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
        }
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.download([url])
        except yt_dlp.utils.DownloadError as exc:
            raise ToolError(f"yt-dlp no pudo descargar la URL: {exc}") from exc

        output = target_dir / OUTPUT_NAME
        if not output.is_file():
            raise ToolError(f"yt-dlp terminó sin generar {OUTPUT_NAME}")
        return output
