import sqlalchemy as sa

from alembic import op

revision = "0045_workbook_edit_revision"
down_revision = "0044_room_cli_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workbook_heads", sa.Column("edit_draft_id", sa.Uuid(), nullable=True))
    op.add_column("document_runs", sa.Column("edit_revision_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("document_runs", "edit_revision_id")
    op.drop_column("workbook_heads", "edit_draft_id")
