"""Bind local OCR evidence and redacted screenshots to their owning room."""

import sqlalchemy as sa

from alembic import op

revision = "0032_image_redactions"
down_revision = "0031_monitor_response_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_images",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *(
            sa.Column(
                key, sa.Uuid(), sa.ForeignKey("chat_files.id", ondelete="CASCADE"), nullable=False
            )
            for key in ("original_id", "text_id", "redacted_id")
        ),
    )
    op.create_index("document_images_conversation_id_idx", "document_images", ["conversation_id"])


def downgrade() -> None:
    op.drop_table("document_images")
