"""User-owned reusable web reading scopes."""

import sqlalchemy as sa
from alembic import op

revision = "0035_saved_pages"
down_revision = "0034_runtime_local_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_pages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        *[sa.Column(k, sa.String(), nullable=False) for k in ("name", "url", "selector")],
        sa.Column("position", sa.Integer(), nullable=False),
    )
    op.create_index("saved_pages_user_id_idx", "saved_pages", ["user_id"])


def downgrade() -> None:
    op.drop_table("saved_pages")
