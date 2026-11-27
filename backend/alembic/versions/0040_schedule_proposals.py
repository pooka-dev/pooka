"""Store bounded room-owned proposals and snapshot each run's scheduled task."""

import sqlalchemy as sa

from alembic import op

revision = "0040_schedule_proposals"
down_revision = "0039_room_cli_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("monitor_rules", sa.Column("task", sa.JSON()))
    op.add_column("monitor_rules", sa.Column("external_consent_at", sa.DateTime()))
    op.add_column("monitor_rules", sa.Column("external_consent_destination", sa.String()))
    with op.batch_alter_table("monitor_runs") as batch:
        batch.add_column(sa.Column("task", sa.JSON()))
        batch.add_column(sa.Column("checkpoint", sa.String()))
        batch.add_column(sa.Column("document_run_id", sa.Uuid()))
        batch.create_foreign_key(
            "monitor_runs_document_run_id_fkey",
            "document_runs",
            ["document_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_table(
        "schedule_proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("deadline", sa.DateTime(), nullable=False),
        sa.Column("cancelled", sa.Boolean(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), sa.ForeignKey("monitor_rules.id", ondelete="SET NULL")),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "schedule_proposals_conversation_id_idx", "schedule_proposals", ["conversation_id"]
    )


def downgrade() -> None:
    op.drop_table("schedule_proposals")
    with op.batch_alter_table("monitor_runs") as batch:
        batch.drop_constraint("monitor_runs_document_run_id_fkey", type_="foreignkey")
        batch.drop_column("document_run_id")
        batch.drop_column("checkpoint")
        batch.drop_column("task")
    op.drop_column("monitor_rules", "external_consent_destination")
    op.drop_column("monitor_rules", "external_consent_at")
    op.drop_column("monitor_rules", "task")
