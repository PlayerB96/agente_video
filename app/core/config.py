import shlex
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración tipada de la aplicación cargada desde entorno / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Video AI Agent"
    app_version: str = "0.2.0"
    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = "sqlite+aiosqlite:///./storage/app.db"
    storage_dir: Path = Path("./storage")
    frontend_dist_dir: Path = Path("./frontend/dist")

    # OpenAI (planificador del agente)
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"

    # MakeMyClip (servidor MCP por stdio, transcripción con whisper.cpp)
    makemyclip_mcp_command: str = "npx"
    makemyclip_mcp_args: str = "-y @makemyclip/editor mcp"
    makemyclip_workspace: Path | None = None
    makemyclip_whisper_path: str = ""
    makemyclip_whisper_model: str = ""
    makemyclip_ffmpeg_path: str = ""
    transcription_language: str = "auto"

    # FFmpeg (render de clips)
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    ffmpeg_video_encoder: str = "libopenh264"

    # Cloudflare R2 (almacenamiento externo de renders, compatible con S3)
    r2_enabled: bool = False
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    r2_endpoint_url: str = ""
    r2_public_base_url: str = ""

    # Google / YouTube OAuth (módulo Redes)
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://127.0.0.1:8000/api/social/youtube/callback"
    # Origen del frontend tras el callback OAuth (Vite en desarrollo).
    frontend_base_url: str = "http://127.0.0.1:5173"
    # Clave Fernet para cifrar access/refresh tokens en SQLite.
    token_encryption_key: str = ""

    # Auth (un solo usuario, aprovisionado por el proveedor)
    auth_secret_key: str = ""
    auth_token_expire_hours: int = 72
    # Solo se usan al arrancar si la tabla users está vacía (luego puedes vaciar el password del .env).
    auth_bootstrap_username: str = ""
    auth_bootstrap_password: str = ""
    provider_contact_email: str = "player.b.1996@gmail.com"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def storage_subdirs(self) -> tuple[Path, ...]:
        return (
            self.storage_dir / "downloads",
            self.storage_dir / "transcripts",
            self.storage_dir / "renders",
            self.storage_dir / "tmp",
            self.storage_dir / "models",
            self.storage_dir / "brand",
        )

    @property
    def mcp_workspace(self) -> Path:
        """Carpeta que MakeMyClip puede leer y escribir (por defecto, storage/)."""
        return (self.makemyclip_workspace or self.storage_dir).resolve()

    @property
    def mcp_args(self) -> list[str]:
        return shlex.split(self.makemyclip_mcp_args)

    @property
    def r2_effective_endpoint(self) -> str:
        """Endpoint S3 de R2; si está vacío o con placeholder, se deriva de r2_account_id."""
        raw = self.r2_endpoint_url.strip()
        if raw and "TU_ACCOUNT_ID" not in raw:
            return raw.rstrip("/")
        account = self.r2_account_id.strip()
        if account:
            return f"https://{account}.r2.cloudflarestorage.com"
        return ""

    @property
    def r2_is_configured(self) -> bool:
        return bool(
            self.r2_enabled
            and self.r2_access_key_id.strip()
            and self.r2_secret_access_key.strip()
            and self.r2_bucket.strip()
            and self.r2_effective_endpoint
            and self.r2_public_base_url.strip()
        )

    @property
    def youtube_oauth_is_configured(self) -> bool:
        return bool(
            self.google_client_id.strip()
            and self.google_client_secret.strip()
            and self.google_redirect_uri.strip()
            and self.token_encryption_key.strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
