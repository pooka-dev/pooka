"""Remember which ego lite profile, and its signed-in sessions, a user's reads use."""

import sqlalchemy as sa

from alembic import op

revision = "0055_browser_profile"
down_revision = "0054_document_checkpoint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("browser_profile", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "browser_profile")
