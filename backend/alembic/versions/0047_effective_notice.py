"""Persist the original business date and the local notice review for a run."""

import sqlalchemy as sa

from alembic import op

revision = "0047_effective_notice"
down_revision = "0046_column_rule_enabled"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_runs", sa.Column("notice_run_id", sa.Uuid()))
    op.add_column("monitor_rules", sa.Column("first_missed_due", sa.DateTime()))
    op.add_column("monitor_runs", sa.Column("business_date", sa.Date()))
    op.add_column("monitor_runs", sa.Column("notice_review", sa.JSON()))


def downgrade() -> None:
    op.drop_column("document_runs", "notice_run_id")
    op.drop_column("monitor_runs", "notice_review")
    op.drop_column("monitor_runs", "business_date")
    op.drop_column("monitor_rules", "first_missed_due")
