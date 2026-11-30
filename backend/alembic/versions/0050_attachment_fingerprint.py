"""Cache the byte identity of local attachments used in notice scans."""

import sqlalchemy as sa

from alembic import op

revision = "0050_attachment_fingerprint"
down_revision = "0049_notice_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_files", sa.Column("content_fingerprint", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_files", "content_fingerprint")
