"""Store the interactive checklist snapshot for each scheduled occurrence."""

import sqlalchemy as sa

from alembic import op

revision = "0042_monitor_run_checklists"
down_revision = "0041_file_pseudonym_vault"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "monitor_runs",
        sa.Column("checklist", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("monitor_runs", "checklist")
