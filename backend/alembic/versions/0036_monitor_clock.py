"""Optional local wall clock with daily or weekly cadence."""

import sqlalchemy as sa
from alembic import op

revision = "0036_monitor_clock"
down_revision = "0035_saved_pages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("monitor_rules", sa.Column("at_time", sa.String(), nullable=True))
    op.add_column("monitor_rules", sa.Column("weekday", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("monitor_rules", "weekday")
    op.drop_column("monitor_rules", "at_time")
