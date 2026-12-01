"""Store how a web schedule handles a CAPTCHA challenge."""

import sqlalchemy as sa

from alembic import op

revision = "0052_monitor_skip_captcha"
down_revision = "0051_monitor_batch_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "monitor_rules",
        sa.Column("skip_captcha", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    op.drop_column("monitor_rules", "skip_captcha")
