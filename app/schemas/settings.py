from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LogoPosition = Literal["top_left", "top_right", "bottom_left", "bottom_right"]
RuleActionType = Literal["youtube_subscribe", "cta_banner", "image_overlay", "logo_pop"]
RulePosition = Literal["top", "center", "bottom"]
RuleAnimation = Literal["fade", "slide_up", "pop"]

HEX_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class BrandSettingsUpdate(BaseModel):
    channel_name: str = Field(default="Mi Canal", min_length=1, max_length=80)
    channel_handle: str = Field(default="@micanal", max_length=80)
    logo_position: LogoPosition = "top_right"
    logo_scale_pct: int = Field(default=14, ge=5, le=40)
    logo_opacity: float = Field(default=0.9, ge=0.1, le=1.0)
    logo_always_visible: bool = False

    font_family: str = Field(default="DejaVu Sans", min_length=1, max_length=80)
    font_size_vertical: int = Field(default=46, ge=20, le=90)
    font_size_horizontal: int = Field(default=40, ge=20, le=90)
    text_color: str = Field(default="#FFFFFF", pattern=HEX_COLOR_PATTERN)
    outline_color: str = Field(default="#000000", pattern=HEX_COLOR_PATTERN)
    primary_color: str = Field(default="#10B981", pattern=HEX_COLOR_PATTERN)
    accent_color: str = Field(default="#F59E0B", pattern=HEX_COLOR_PATTERN)
    banner_bg_color: str = Field(default="#09090B", pattern=HEX_COLOR_PATTERN)


class BrandSettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    channel_name: str
    channel_handle: str
    logo_url: str | None = None
    logo_position: LogoPosition
    logo_scale_pct: int
    logo_opacity: float
    logo_always_visible: bool

    font_family: str
    font_size_vertical: int
    font_size_horizontal: int
    text_color: str
    outline_color: str
    primary_color: str
    accent_color: str
    banner_bg_color: str
    updated_at: datetime


class KeywordRuleCreate(BaseModel):
    enabled: bool = True
    keywords: str = Field(min_length=2, max_length=300)
    action_type: RuleActionType = "cta_banner"
    display_text: str = Field(default="", max_length=140)
    position: RulePosition = "bottom"
    duration_sec: float = Field(default=3.0, ge=0.8, le=10.0)
    animation: RuleAnimation = "slide_up"


class KeywordRuleUpdate(BaseModel):
    enabled: bool = True
    keywords: str = Field(min_length=2, max_length=300)
    action_type: RuleActionType = "cta_banner"
    display_text: str = Field(default="", max_length=140)
    position: RulePosition = "bottom"
    duration_sec: float = Field(default=3.0, ge=0.8, le=10.0)
    animation: RuleAnimation = "slide_up"


class KeywordRuleRead(BaseModel):
    id: int
    enabled: bool
    keywords: str
    action_type: RuleActionType
    display_text: str
    asset_url: str | None = None
    position: RulePosition
    duration_sec: float
    animation: RuleAnimation
    created_at: datetime


class SettingsBundleRead(BaseModel):
    brand: BrandSettingsRead
    rules: list[KeywordRuleRead]
    available_fonts: list[str]
