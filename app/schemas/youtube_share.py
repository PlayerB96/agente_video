from typing import Literal

from pydantic import BaseModel, Field

ShareFormat = Literal["shorts", "video"]
PrivacyStatus = Literal["private", "unlisted", "public"]


class YouTubeShareSuggestRequest(BaseModel):
    format: ShareFormat | None = None


class YouTubeShareSuggestResponse(BaseModel):
    title: str
    description: str
    tags: list[str]
    suggested_format: ShareFormat
    duration_sec: float
    platform: str
    mode: str


class YouTubeShareRequest(BaseModel):
    account_id: int
    format: ShareFormat = "video"
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=15)
    privacy_status: PrivacyStatus = "private"


class YouTubeShareResponse(BaseModel):
    video_id: str
    watch_url: str
    privacy_status: str
    thumbnail_uploaded: bool = False
    thumbnail_error: str | None = None


class YouTubeMarkPublishedRequest(BaseModel):
    watch_url: str | None = Field(default=None, max_length=500)
    video_id: str | None = Field(default=None, max_length=32)
