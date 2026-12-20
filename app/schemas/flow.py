from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, HttpUrl

from app.agent.tools.presets import DEFAULT_FRAMING, DEFAULT_PLATFORM, FramingMode, PlatformKey

FlowMode = Literal["clips", "long_form"]
LongTransition = Literal["cut", "crossfade", "fade_black"]


def _as_int(value: object) -> object:
    """Los formularios llegan como texto; convierte "15" a 15 antes de validar el Literal."""
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return value


TargetMinutes = Annotated[Literal[5, 10, 15], BeforeValidator(_as_int)]


class FlowRunCreate(BaseModel):
    """Payload para lanzar el flujo desde el nodo Inicio."""

    source_url: HttpUrl
    instructions: str = Field(min_length=5, max_length=2000)
    max_clips: int = Field(default=3, ge=1, le=5)
    platform: PlatformKey = DEFAULT_PLATFORM
    framing_mode: FramingMode = DEFAULT_FRAMING
    burn_subtitles: bool = True
    apply_brand_config: bool = True
    mode: FlowMode = "clips"
    target_minutes: TargetMinutes | None = None
    transition: LongTransition = "cut"


class FlowRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    source_url: str
    instructions: str
    max_clips: int
    platform: str
    framing_mode: str
    burn_subtitles: bool
    apply_brand_config: bool
    mode: str
    target_minutes: int | None
    transition: str
    error: str | None
    created_at: datetime
    updated_at: datetime


class FlowSegmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_index: int
    title: str
    start_sec: float
    end_sec: float


class FlowStepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    node_key: str
    status: str
    message: str
    duration_ms: int | None
    created_at: datetime


class FlowRunDetail(BaseModel):
    run: FlowRunRead
    steps: list[FlowStepRead]
    segments: list[FlowSegmentRead] = []


class ActiveFlowRead(BaseModel):
    id: str
    status: str
    source_url: str
    platform: str
    max_clips: int
    rendered_clips: int
    current_step: str | None
    current_message: str
    created_at: datetime


class RenderRead(BaseModel):
    id: int
    run_id: str
    title: str
    start_sec: float
    end_sec: float
    size_bytes: int
    created_at: datetime
    url: str
    kind: str = "clip"
    platform: str | None = None
    mode: str | None = None
    thumbnail_url: str | None = None
    thumbnail_config: dict[str, Any] | None = None
    youtube_video_id: str | None = None
    youtube_url: str | None = None
    youtube_published_at: datetime | None = None
