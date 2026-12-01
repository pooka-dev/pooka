"""Preserve the due time and execution mode of queued schedules."""

import sqlalchemy as sa

from alembic import op
from app.db.base import UTCDateTime

revision = "0051_monitor_batch_queue"
down_revision = "0050_attachment_fingerprint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("monitor_runs", sa.Column("scheduled_for", UTCDateTime(), nullable=True))
    op.add_column(
        "monitor_runs",
        sa.Column("allow_parallel", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("monitor_runs", sa.Column("queue_position", sa.Integer(), nullable=True))
    op.create_index("monitor_runs_queue_position_idx", "monitor_runs", ["queue_position"])


def downgrade() -> None:
    op.drop_index("monitor_runs_queue_position_idx", table_name="monitor_runs")
    op.drop_column("monitor_runs", "queue_position")
    op.drop_column("monitor_runs", "allow_parallel")
    op.drop_column("monitor_runs", "scheduled_for")
