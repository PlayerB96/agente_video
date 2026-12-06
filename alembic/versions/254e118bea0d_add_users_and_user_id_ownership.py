"""add users and user_id ownership

Revision ID: 254e118bea0d
Revises: d28cecfa618d
Create Date: 2026-12-05 19:42:31.788365

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "254e118bea0d"
down_revision: str | Sequence[str] | None = "d28cecfa618d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_users_username"), ["username"], unique=True)

    with op.batch_alter_table("flow_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f("ix_flow_runs_user_id"), ["user_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_flow_runs_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("social_accounts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f("ix_social_accounts_user_id"), ["user_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_social_accounts_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("social_accounts", schema=None) as batch_op:
        batch_op.drop_constraint("fk_social_accounts_user_id_users", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_social_accounts_user_id"))
        batch_op.drop_column("user_id")

    with op.batch_alter_table("flow_runs", schema=None) as batch_op:
        batch_op.drop_constraint("fk_flow_runs_user_id_users", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_flow_runs_user_id"))
        batch_op.drop_column("user_id")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_username"))

    op.drop_table("users")
