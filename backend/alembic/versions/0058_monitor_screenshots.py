"""Add per-rule visited-page screenshot retention fields and run screenshot columns.

Revision ID: 0058_monitor_screenshots
Revises: 0057_api_turn_usage
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0058_monitor_screenshots"
down_revision: str | None = "0057_api_turn_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "monitor_rules",
        sa.Column(
            "keep_screenshots",
            sa.Boolean(),
            nullable=False,
            server_default="1",
        ),
    )
    with op.batch_alter_table("monitor_runs") as batch_op:
        batch_op.add_column(sa.Column("screenshot_file_id", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column("screenshot_expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("screenshot_status", sa.String(length=32), nullable=True))
        batch_op.create_foreign_key(
            "monitor_runs_screenshot_file_id_fkey",
            "chat_files",
            ["screenshot_file_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "monitor_runs_screenshot_expires_at_idx",
            ["screenshot_expires_at"],
        )


def downgrade() -> None:
    with op.batch_alter_table("monitor_runs") as batch_op:
        batch_op.drop_index("monitor_runs_screenshot_expires_at_idx")
        batch_op.drop_constraint("monitor_runs_screenshot_file_id_fkey", type_="foreignkey")
        batch_op.drop_column("screenshot_status")
        batch_op.drop_column("screenshot_expires_at")
        batch_op.drop_column("screenshot_file_id")
    op.drop_column("monitor_rules", "keep_screenshots")
