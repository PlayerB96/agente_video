from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SocialAccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    external_account_id: str
    display_name: str
    handle: str
    channel_url: str
    avatar_url: str | None
    status: str
    scopes: str
    created_at: datetime
    updated_at: datetime


class YouTubeOAuthStatus(BaseModel):
    configured: bool
    redirect_uri: str
    message: str | None = None


class YouTubeConnectResponse(BaseModel):
    auth_url: str
