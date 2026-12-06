from sqlalchemy import Boolean, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class BrandSettings(TimestampMixin, Base):
    """Configuración visual y de marca del canal (registro único id=1)."""

    __tablename__ = "brand_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    channel_name: Mapped[str] = mapped_column(String(80), default="Mi Canal", server_default="Mi Canal")
    channel_handle: Mapped[str] = mapped_column(String(80), default="@micanal", server_default="@micanal")
    logo_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_position: Mapped[str] = mapped_column(String(24), default="top_right", server_default="top_right")
    logo_scale_pct: Mapped[int] = mapped_column(Integer, default=14, server_default="14")
    logo_opacity: Mapped[float] = mapped_column(Float, default=0.9, server_default="0.9")
    logo_always_visible: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    font_family: Mapped[str] = mapped_column(String(80), default="DejaVu Sans", server_default="DejaVu Sans")
    font_size_vertical: Mapped[int] = mapped_column(Integer, default=46, server_default="46")
    font_size_horizontal: Mapped[int] = mapped_column(Integer, default=40, server_default="40")
    text_color: Mapped[str] = mapped_column(String(16), default="#FFFFFF", server_default="#FFFFFF")
    outline_color: Mapped[str] = mapped_column(String(16), default="#000000", server_default="#000000")
    primary_color: Mapped[str] = mapped_column(String(16), default="#10B981", server_default="#10B981")
    accent_color: Mapped[str] = mapped_column(String(16), default="#F59E0B", server_default="#F59E0B")
    banner_bg_color: Mapped[str] = mapped_column(String(16), default="#09090B", server_default="#09090B")


class KeywordRule(TimestampMixin, Base):
    """Regla disparada cuando Whisper detecta una palabra o frase clave en el audio."""

    __tablename__ = "keyword_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    keywords: Mapped[str] = mapped_column(Text)
    action_type: Mapped[str] = mapped_column(String(24), default="cta_banner", server_default="cta_banner")
    display_text: Mapped[str] = mapped_column(String(140), default="", server_default="")
    asset_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[str] = mapped_column(String(16), default="bottom", server_default="bottom")
    duration_sec: Mapped[float] = mapped_column(Float, default=3.0, server_default="3.0")
    animation: Mapped[str] = mapped_column(String(16), default="slide_up", server_default="slide_up")
