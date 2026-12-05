"""Per-user default model for each chat runner."""

import sqlalchemy as sa

from alembic import op

revision = "0056_runtime_default_model"
down_revision = "0055_browser_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_default_models",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("engine", sa.String(16), primary_key=True),
        sa.Column("model", sa.String(128), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("runtime_default_models")
