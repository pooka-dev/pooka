"""Keep omitted proposals beside the approved workbook changes."""

import sqlalchemy as sa

from alembic import op

revision = "0054_document_checkpoint"
down_revision = "0053_monitor_browser"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_runs", sa.Column("excluded_changes", sa.JSON(), nullable=True))
    op.add_column(
        "document_runs",
        sa.Column("proposal_file_id", sa.Uuid(), sa.ForeignKey("chat_files.id"), nullable=True),
        inline_references=True,
    )
    op.add_column("document_runs", sa.Column("proposal_sha256", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("document_runs", "proposal_sha256")
    op.drop_column("document_runs", "proposal_file_id")
    op.drop_column("document_runs", "excluded_changes")
