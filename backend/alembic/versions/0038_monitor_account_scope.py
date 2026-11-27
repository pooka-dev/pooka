"""Persist the opaque account label and the read scope of each monitor run and baseline."""

import sqlalchemy as sa

from alembic import op

revision = "0038_monitor_account_scope"
down_revision = "0037_protected_columns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing baselines keep a NULL scope; the service reads it as the rule's room, URL,
    # selector and response scope without an account, which is how those snapshots were read.
    op.add_column("monitor_rules", sa.Column("account", sa.String(), nullable=True))
    op.add_column("monitor_rules", sa.Column("baseline_scope", sa.JSON(), nullable=True))
    op.add_column("monitor_runs", sa.Column("account", sa.String(), nullable=True))
    op.add_column("monitor_runs", sa.Column("selector", sa.String(), nullable=True))
    op.add_column("monitor_runs", sa.Column("response_scope", sa.JSON(), nullable=True))
    # Runs queued before this revision read the rule's scope at that time.
    op.execute(
        "UPDATE monitor_runs SET "
        "selector = (SELECT selector FROM monitor_rules WHERE monitor_rules.id = rule_id), "
        "response_scope = (SELECT response_scope FROM monitor_rules WHERE monitor_rules.id = rule_id)"
    )


def downgrade() -> None:
    op.drop_column("monitor_runs", "response_scope")
    op.drop_column("monitor_runs", "selector")
    op.drop_column("monitor_runs", "account")
    op.drop_column("monitor_rules", "baseline_scope")
    op.drop_column("monitor_rules", "account")
