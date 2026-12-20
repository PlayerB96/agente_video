"""add youtube publish fields to renders

Revision ID: c3a9f1e82b44
Revises: 254e118bea0d
Create Date: 2026-03-08 21:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3a9f1e82b44"
down_revision: str | Sequence[str] | None = "254e118bea0d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("renders", schema=None) as batch_op:
        batch_op.add_column(sa.Column("youtube_video_id", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("youtube_url", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("youtube_published_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("renders", schema=None) as batch_op:
        batch_op.drop_column("youtube_published_at")
        batch_op.drop_column("youtube_url")
        batch_op.drop_column("youtube_video_id")
