"""Add prompt schedule runner configuration columns to monitor_rules.

Revision ID: 0059_prompt_schedules
Revises: 0058_monitor_screenshots
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0059_prompt_schedules"
down_revision: str | None = "0058_monitor_screenshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitor_rules", sa.Column("prompt_engine", sa.String(length=32), nullable=True))
    op.add_column("monitor_rules", sa.Column("prompt_model", sa.String(length=256), nullable=True))
    op.add_column("monitor_rules", sa.Column("prompt_effort", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("monitor_rules", "prompt_effort")
    op.drop_column("monitor_rules", "prompt_model")
    op.drop_column("monitor_rules", "prompt_engine")
