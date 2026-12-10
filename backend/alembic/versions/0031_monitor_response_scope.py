"""Optional same-origin response field scope for room monitors."""

import sqlalchemy as sa
from alembic import op

revision = "0031_monitor_response_scope"
down_revision = "0030_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("monitor_rules", sa.Column("response_scope", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("monitor_rules", "response_scope")
