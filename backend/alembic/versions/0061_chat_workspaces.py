"""Add per-conversation chat workspace columns (Phase 1, F10/F11).

Revision ID: 0061_chat_workspaces
Revises: 0060_extensions_phase0
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0061_chat_workspaces"
down_revision = "0060_extensions_phase0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("workspace_path", sa.String(length=1024), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "workspace_is_custom",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_index(
        "conversations_workspace_path_idx",
        "conversations",
        ["workspace_path"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("conversations_workspace_path_idx", table_name="conversations")
    op.drop_column("conversations", "workspace_is_custom")
    op.drop_column("conversations", "workspace_path")
