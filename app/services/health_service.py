import shutil
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.repositories.health_repository import HealthRepository
from app.schemas.health import ComponentCheck, HealthResponse

OPENAI_PLACEHOLDER = "PEGA_AQUI"
OPENAI_KEY_MAX_LEN = 200  # Una API key de OpenAI mide ~164 caracteres


class HealthService:
    """Evalúa el estado del entorno y de los motores locales del agente."""

    def __init__(
        self,
        settings: Settings,
        repository: HealthRepository | None = None,
    ) -> None:
        self._settings = settings
        self._repository = repository or HealthRepository()

    async def get_health(self, session: AsyncSession) -> HealthResponse:
        components: dict[str, ComponentCheck] = {}

        components["database"] = await self._check_database(session)
        components["ffmpeg"] = self._check_ffmpeg()
        components["whisper"] = self._check_whisper()
        components["makemyclip_mcp"] = self._check_mcp()
        components["openai"] = self._check_openai()
        components["r2_storage"] = self._check_r2()

        overall_ok = components["database"].status == "ok"
        return HealthResponse(
            status="ok" if overall_ok else "degraded",
            app_name=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.app_env,
            components=components,
        )

    async def _check_database(self, session: AsyncSession) -> ComponentCheck:
        try:
            db_ok = await self._repository.check_database(session)
        except Exception as exc:  # pragma: no cover - defensivo ante fallos IO
            return ComponentCheck(status="degraded", detail=f"Error de conexión SQLite: {exc}")
        return ComponentCheck(
            status="ok" if db_ok else "degraded",
            detail="SQLite async disponible" if db_ok else "Respuesta inesperada en SQLite",
        )

    def _check_ffmpeg(self) -> ComponentCheck:
        path = shutil.which(self._settings.ffmpeg_bin)
        if path is None:
            return ComponentCheck(
                status="missing",
                detail=f"Binario '{self._settings.ffmpeg_bin}' no encontrado en PATH",
            )
        return ComponentCheck(status="ok", detail=f"Disponible en {path}")

    def _check_whisper(self) -> ComponentCheck:
        binary = self._settings.makemyclip_whisper_path
        model = self._settings.makemyclip_whisper_model
        if not binary and not model:
            return ComponentCheck(
                status="unconfigured",
                detail="Define MAKEMYCLIP_WHISPER_PATH y MAKEMYCLIP_WHISPER_MODEL en .env",
            )
        if not Path(binary).is_file():
            return ComponentCheck(status="missing", detail=f"whisper-cli no existe: {binary}")
        if not Path(model).is_file():
            return ComponentCheck(status="missing", detail=f"Modelo no existe: {model}")
        return ComponentCheck(status="ok", detail=f"whisper-cli + {Path(model).name}")

    def _check_mcp(self) -> ComponentCheck:
        command = self._settings.makemyclip_mcp_command
        resolved = command if Path(command).is_absolute() else shutil.which(command)
        if resolved is None:
            return ComponentCheck(
                status="missing",
                detail=f"Comando MCP '{command}' no encontrado (requiere Node 22)",
            )
        return ComponentCheck(
            status="ok",
            detail=f"{command} -> MakeMyClip por stdio (workspace: {self._settings.mcp_workspace})",
        )

    def _check_openai(self) -> ComponentCheck:
        key = self._settings.openai_api_key
        if not key or key.startswith(OPENAI_PLACEHOLDER):
            return ComponentCheck(
                status="unconfigured",
                detail="Falta OPENAI_API_KEY en .env",
            )
        if len(key) > OPENAI_KEY_MAX_LEN:
            return ComponentCheck(
                status="degraded",
                detail="OPENAI_API_KEY parece duplicada (demasiado larga); pega una sola vez",
            )
        return ComponentCheck(status="ok", detail=f"Configurado ({self._settings.openai_model})")

    def _check_r2(self) -> ComponentCheck:
        if not self._settings.r2_enabled:
            return ComponentCheck(status="unconfigured", detail="Desactivado (usando disco local)")
        if not self._settings.r2_is_configured:
            return ComponentCheck(status="degraded", detail="R2_ENABLED=true pero faltan variables R2_* en .env")
        return ComponentCheck(status="ok", detail=f"Bucket {self._settings.r2_bucket} configurado")
