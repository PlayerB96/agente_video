from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def _new_run_id() -> str:
    return uuid4().hex


class FlowRun(TimestampMixin, Base):
    """Una ejecución del flujo de automatización (Inicio -> Fin)."""

    __tablename__ = "flow_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_run_id)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    source_url: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text)
    max_clips: Mapped[int] = mapped_column(Integer, default=3)
    platform: Mapped[str] = mapped_column(String(32), default="youtube_shorts", server_default="youtube_shorts")
    framing_mode: Mapped[str] = mapped_column(String(32), default="blur_bg", server_default="blur_bg")
    burn_subtitles: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    apply_brand_config: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # clips: varios cortes independientes. long_form: un solo video editado con segmentos y transiciones.
    mode: Mapped[str] = mapped_column(String(16), default="clips", server_default="clips")
    target_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transition: Mapped[str] = mapped_column(String(16), default="cut", server_default="cut")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class FlowSegment(TimestampMixin, Base):
    """Fragmento elegido por el planificador de video largo, en orden de aparición en la salida."""

    __tablename__ = "flow_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("flow_runs.id", ondelete="CASCADE"),
        index=True,
    )
    order_index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    start_sec: Mapped[float] = mapped_column(Float)
    end_sec: Mapped[float] = mapped_column(Float)


class FlowStep(TimestampMixin, Base):
    """Estado de un nodo del flujo dentro de una ejecución."""

    __tablename__ = "flow_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("flow_runs.id", ondelete="CASCADE"),
        index=True,
    )
    node_key: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Render(TimestampMixin, Base):
    """Clip final renderizado y disponible en la biblioteca de Renders."""

    __tablename__ = "renders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("flow_runs.id", ondelete="CASCADE"),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200))
    file_path: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    public_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_sec: Mapped[float] = mapped_column(Float)
    end_sec: Mapped[float] = mapped_column(Float)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(16), default="clip", server_default="clip")
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    youtube_video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    youtube_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    youtube_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
