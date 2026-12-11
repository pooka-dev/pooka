"""Add connector server names, discovery failures and the workspace cleanup notice (PD-41/42/47).

Revision ID: 0064_extensions_rework
Revises: 0063_extensions_catalog
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0064_extensions_rework"
down_revision = "0063_extensions_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("installed_extensions") as batch:
        batch.add_column(sa.Column("server_name", sa.String(length=255), nullable=True))
        batch.add_column(
            sa.Column(
                "name_from_server", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
    with op.batch_alter_table("user_extension_settings") as batch:
        batch.add_column(
            sa.Column("discovery_failures", sa.Text(), nullable=False, server_default="{}")
        )
        batch.add_column(sa.Column("workspace_notice", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("user_extension_settings") as batch:
        batch.drop_column("workspace_notice")
        batch.drop_column("discovery_failures")
    with op.batch_alter_table("installed_extensions") as batch:
        batch.drop_column("name_from_server")
        batch.drop_column("server_name")
