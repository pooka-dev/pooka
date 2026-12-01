"""Choose a browser for new schedules and pin it on each rule."""

import sqlalchemy as sa

from alembic import op

revision = "0053_monitor_browser"
down_revision = "0052_monitor_skip_captcha"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, field in [
        ("users", "monitor_browser"),
        ("monitor_rules", "browser"),
        ("monitor_runs", "browser"),
    ]:
        op.add_column(
            table, sa.Column(field, sa.String(), nullable=False, server_default="ego-lite")
        )


def downgrade() -> None:
    op.drop_column("monitor_runs", "browser")
    op.drop_column("monitor_rules", "browser")
    op.drop_column("users", "monitor_browser")
