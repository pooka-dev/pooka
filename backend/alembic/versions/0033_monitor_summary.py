"""Persist the user-selected engine and outbound permission for each recurring job."""

import sqlalchemy as sa
from alembic import op

revision = "0033_monitor_summary"
down_revision = "0032_image_redactions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "monitor_rules",
        sa.Column("summary_engine", sa.String(), nullable=False, server_default="diff"),
    )
    op.add_column(
        "monitor_rules",
        sa.Column("allow_external", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("monitor_rules", "allow_external")
    op.drop_column("monitor_rules", "summary_engine")
