"""Record when new CLI turns began for the local room timeline."""

import sqlalchemy as sa

from alembic import op

revision = "0043_cli_turn_started"
down_revision = "0042_monitor_run_checklists"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cli_turns", sa.Column("started_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("cli_turns", "started_at")
