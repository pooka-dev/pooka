import sqlalchemy as sa

from alembic import op

revision = "0046_column_rule_enabled"
down_revision = "0045_workbook_edit_revision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "protected_columns",
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM protected_columns WHERE enabled = 0"))
    op.drop_column("protected_columns", "enabled")
