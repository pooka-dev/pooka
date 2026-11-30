"""Keep confirmed source hashes and a rule-local registration history."""

import sqlalchemy as sa

from alembic import op

revision = "0048_notice_registry"
down_revision = "0047_effective_notice"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_runs", sa.Column("notice_business_date", sa.Date()))
    op.add_column("document_runs", sa.Column("notice_created_at", sa.DateTime()))
    op.execute(
        sa.text("""UPDATE document_runs SET (notice_business_date, notice_created_at) =
        (SELECT business_date, created_at FROM monitor_runs WHERE monitor_runs.id = document_runs.notice_run_id)
        WHERE notice_run_id IS NOT NULL""")
    )
    op.add_column("monitor_rules", sa.Column("dismissed_notice_hashes", sa.JSON()))
    op.add_column("monitor_rules", sa.Column("notice_pins", sa.JSON()))
    op.create_table(
        "notice_registration_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "rule_id",
            sa.Uuid(),
            sa.ForeignKey("monitor_rules.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("before", sa.JSON(), nullable=False),
        sa.Column("after", sa.JSON(), nullable=False),
        sa.Column("dismissed", sa.JSON(), nullable=False),
        sa.Column("removed", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("document_runs", "notice_business_date")
    op.drop_column("document_runs", "notice_created_at")
    op.drop_table("notice_registration_events")
    op.drop_column("monitor_rules", "notice_pins")
    op.drop_column("monitor_rules", "dismissed_notice_hashes")
