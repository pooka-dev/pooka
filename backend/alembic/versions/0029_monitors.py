"""Room monitoring schedules and checkpoints."""

import sqlalchemy as sa
from alembic import op

revision = "0029_monitors"
down_revision = "0028_document_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitor_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *[
            sa.Column(name, sa.String(), nullable=False)
            for name in ("name", "url", "selector", "timezone", "last_status")
        ],
        sa.Column("interval_minutes", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("next_due", sa.DateTime(), nullable=False),
        sa.Column("missed_count", sa.Integer(), nullable=False),
        sa.Column("active_id", sa.Uuid()),
        sa.Column("baseline_id", sa.Uuid(), sa.ForeignKey("chat_files.id", ondelete="SET NULL")),
    )
    op.create_index("monitor_rules_conversation_id_idx", "monitor_rules", ["conversation_id"])
    op.create_index("monitor_rules_next_due_idx", "monitor_rules", ["next_due"])
    op.create_table(
        "monitor_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rule_id",
            sa.Uuid(),
            sa.ForeignKey("monitor_rules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *[
            sa.Column(name, sa.String(), nullable=False)
            for name in ("occurrence", "status", "summary", "source_url")
        ],
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("lease_until", sa.DateTime()),
        sa.Column("space_id", sa.Integer()),
        sa.Column("source_file_id", sa.Uuid(), sa.ForeignKey("chat_files.id", ondelete="SET NULL")),
        sa.UniqueConstraint("rule_id", "occurrence"),
    )
    op.create_index("monitor_runs_rule_id_idx", "monitor_runs", ["rule_id"])


def downgrade() -> None:
    op.drop_table("monitor_runs")
    op.drop_table("monitor_rules")
