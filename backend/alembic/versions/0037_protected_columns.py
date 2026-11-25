"""Room- and workbook-specific rules. Cell values never belong to this table."""

import sqlalchemy as sa

from alembic import op

revision = "0037_protected_columns"
down_revision = "0036_monitor_clock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "protected_columns",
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
        sa.Column("sheet", sa.String(31), primary_key=True),
        sa.Column("column", sa.String(3), primary_key=True),
        sa.Column("header_row", sa.Integer(), nullable=False),
        sa.Column("header_fingerprint", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("revision", sa.Uuid(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("protected_columns")
