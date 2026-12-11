"""Add installed_extensions table (Phase 3-4: MCP connectors, plugins, discovered items).

Revision ID: 0063_extensions_catalog
Revises: 0062_artifacts
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0063_extensions_catalog"
down_revision = "0062_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "installed_extensions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="manual"),
        sa.Column("source_path", sa.String(length=1024), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("parent_plugin_id", sa.Uuid(), nullable=True),
        sa.Column("transport", sa.String(length=16), nullable=True),
        sa.Column("endpoint_url", sa.String(length=1024), nullable=True),
        sa.Column("command_json", sa.Text(), nullable=True),
        sa.Column("env_keys_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("tools_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("auth_state", sa.String(length=24), nullable=False, server_default="ready"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["parent_plugin_id"], ["installed_extensions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "slug", name="uq_installed_ext_user_slug"),
    )
    op.create_index(
        "installed_extensions_user_id_idx", "installed_extensions", ["user_id"], unique=False
    )
    op.create_index(
        "installed_extensions_parent_plugin_id_idx",
        "installed_extensions",
        ["parent_plugin_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("installed_extensions_parent_plugin_id_idx", table_name="installed_extensions")
    op.drop_index("installed_extensions_user_id_idx", table_name="installed_extensions")
    op.drop_table("installed_extensions")
