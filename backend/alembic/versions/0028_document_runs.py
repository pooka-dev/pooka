"""Room-scoped document runs and atomic workbook head pointers."""

import sqlalchemy as sa

from alembic import op

revision = "0028_document_runs"
down_revision = "0027_user_magic_link_epoch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workbook_heads",
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "workbook_id",
            sa.Uuid(),
            sa.ForeignKey("chat_files.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("current_file_id", sa.Uuid(), sa.ForeignKey("chat_files.id"), nullable=False),
    )
    op.create_table(
        "document_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workbook_id",
            sa.Uuid(),
            sa.ForeignKey("chat_files.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("chat_files.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("base_version_id", sa.Uuid(), sa.ForeignKey("chat_files.id"), nullable=False),
        sa.Column("base_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("evidence_ir", sa.JSON(), nullable=False),
        sa.Column("workbook_ir", sa.JSON(), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column("draft_file_id", sa.Uuid(), sa.ForeignKey("chat_files.id")),
        sa.Column("draft_sha256", sa.String(64)),
        sa.Column("workbook_filename", sa.String(255), nullable=False),
        sa.Column("source_filename", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("document_runs_conversation_id_idx", "document_runs", ["conversation_id"])


def downgrade() -> None:
    op.drop_table("document_runs")
    op.drop_table("workbook_heads")
