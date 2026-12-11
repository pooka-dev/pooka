"""Add room chat pseudonym vaults, user extension settings, and room permission level.

Revision ID: 0060_extensions_phase0
Revises: 0059_prompt_schedules
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0060_extensions_phase0"
down_revision: str | None = "0059_prompt_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "room_cli_preferences",
        sa.Column("permission_level", sa.Integer(), nullable=True),
    )
    op.create_table(
        "room_chat_pseudonym_vaults",
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "user_extension_settings",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("default_permission_level", sa.Integer(), nullable=False, server_default="3"),
        sa.Column(
            "pseudonym_preview_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column("trusted_connectors", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("disabled_extensions", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("dismissed_discoveries", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("default_workspace_path", sa.String(length=1024), nullable=True),
        sa.Column(
            "files_limit_bytes",
            sa.BigInteger(),
            nullable=False,
            server_default="10000000000",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("user_extension_settings")
    op.drop_table("room_chat_pseudonym_vaults")
    op.drop_column("room_cli_preferences", "permission_level")
