"""Per-user selection of an installed loopback inference model."""

import sqlalchemy as sa

from alembic import op

revision = "0034_runtime_local_model"
down_revision = "0033_monitor_summary"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_local_models",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("base_url", sa.String(256), nullable=False),
        sa.Column("model", sa.String(256), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("runtime_local_models")
