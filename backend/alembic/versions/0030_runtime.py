"""Local engine preferences and user-approved room dictionaries."""

import sqlalchemy as sa

from alembic import op

revision = "0030_runtime"
down_revision = "0029_monitors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_priorities",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("task", sa.String(16), primary_key=True),
        sa.Column("engines", sa.JSON(), nullable=False),
    )
    op.create_table(
        "alias_map",
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("alias", sa.String(256), primary_key=True),
        sa.Column("canonical", sa.String(256), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
    )

    op.create_table(
        "cli_turns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("engine", sa.String(16), nullable=False),
        sa.Column("prompt", sa.String(), nullable=False),
        sa.Column("answer", sa.String(), nullable=False),
    )
    op.create_index("cli_turns_conversation_id_idx", "cli_turns", ["conversation_id"])


def downgrade() -> None:
    op.drop_table("cli_turns")
    op.drop_table("alias_map")
    op.drop_table("runtime_priorities")
