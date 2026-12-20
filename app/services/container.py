"""Composición de servicios y motores (singletons por proceso). Los routers los inyectan con Depends."""

from functools import lru_cache

from app.agent.mcp.client import MakeMyClipClient
from app.agent.orchestrator.long_planner import OpenAILongFormPlanner
from app.agent.orchestrator.planner import OpenAIClipPlanner
from app.agent.orchestrator.thumbnail_planner import OpenAIThumbnailPlanner
from app.agent.orchestrator.youtube_seo_planner import OpenAIYouTubeSeoPlanner
from app.agent.tools.bg_remover import RembgRemover
from app.agent.tools.ffmpeg import FFmpegRenderer
from app.agent.tools.ytdlp import YtDlpDownloader
from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.services.auth_service import AuthService
from app.services.event_bus import FlowEventBus
from app.services.flow_runner import FlowRunner
from app.services.flow_service import FlowService
from app.services.r2_storage import ObjectStorage, R2Storage
from app.services.render_service import RenderService
from app.services.settings_service import SettingsService
from app.services.social_service import SocialService
from app.services.thumbnail_service import ThumbnailService
from app.services.token_crypto import TokenCrypto
from app.services.youtube_oauth import YouTubeOAuthClient
from app.services.youtube_share_service import YouTubeShareService
from app.services.youtube_upload import YouTubeUploader


@lru_cache
def get_event_bus() -> FlowEventBus:
    return FlowEventBus()


@lru_cache
def get_object_storage() -> ObjectStorage | None:
    settings = get_settings()
    if not settings.r2_is_configured:
        return None
    return R2Storage(
        endpoint_url=settings.r2_effective_endpoint,
        access_key_id=settings.r2_access_key_id,
        secret_access_key=settings.r2_secret_access_key,
        bucket=settings.r2_bucket,
        public_base_url=settings.r2_public_base_url,
    )


@lru_cache
def get_flow_service() -> FlowService:
    settings = get_settings()
    runner = FlowRunner(
        session_factory=AsyncSessionLocal,
        bus=get_event_bus(),
        downloader=YtDlpDownloader(),
        transcriber=MakeMyClipClient(settings),
        planner=OpenAIClipPlanner(api_key=settings.openai_api_key, model=settings.openai_model),
        long_planner=OpenAILongFormPlanner(api_key=settings.openai_api_key, model=settings.openai_model),
        renderer=FFmpegRenderer(
            ffmpeg_bin=settings.ffmpeg_bin,
            ffprobe_bin=settings.ffprobe_bin,
            video_encoder=settings.ffmpeg_video_encoder,
        ),
        storage_dir=settings.storage_dir.resolve(),
        transcription_language=settings.transcription_language,
        ffmpeg_bin=settings.ffmpeg_bin,
        object_storage=get_object_storage(),
    )
    return FlowService(runner=runner)


@lru_cache
def get_render_service() -> RenderService:
    return RenderService(object_storage=get_object_storage())


@lru_cache
def get_settings_service() -> SettingsService:
    settings = get_settings()
    return SettingsService(brand_dir=(settings.storage_dir / "brand").resolve())


@lru_cache
def get_thumbnail_service() -> ThumbnailService:
    settings = get_settings()
    return ThumbnailService(
        storage_dir=settings.storage_dir.resolve(),
        frame_extractor=FFmpegRenderer(
            ffmpeg_bin=settings.ffmpeg_bin,
            ffprobe_bin=settings.ffprobe_bin,
            video_encoder=settings.ffmpeg_video_encoder,
        ),
        bg_remover=RembgRemover(),
        planner=OpenAIThumbnailPlanner(api_key=settings.openai_api_key, model=settings.openai_model),
        object_storage=get_object_storage(),
    )


@lru_cache
def get_social_service() -> SocialService:
    settings = get_settings()
    oauth: YouTubeOAuthClient | None = None
    crypto: TokenCrypto | None = None
    if settings.youtube_oauth_is_configured:
        oauth = YouTubeOAuthClient(
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            redirect_uri=settings.google_redirect_uri,
        )
        crypto = TokenCrypto(settings.token_encryption_key)
    return SocialService(settings=settings, oauth=oauth, crypto=crypto)


@lru_cache
def get_auth_service() -> AuthService:
    return AuthService(settings=get_settings())


@lru_cache
def get_youtube_share_service() -> YouTubeShareService:
    settings = get_settings()
    return YouTubeShareService(
        social=get_social_service(),
        seo_planner=OpenAIYouTubeSeoPlanner(api_key=settings.openai_api_key, model=settings.openai_model),
        uploader=YouTubeUploader(),
        object_storage=get_object_storage(),
    )
