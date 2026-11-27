"""Store the selected general-chat CLI and effort for each room."""

import sqlalchemy as sa

from alembic import op

revision = "0039_room_cli_preferences"
down_revision = "0038_monitor_account_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "room_cli_preferences",
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("engine", sa.String(16), nullable=False),
        sa.Column("effort", sa.String(16), nullable=False),
    )

    # Earlier releases recorded the engine on completed turns but did not keep effort.
    op.execute(
        "INSERT INTO room_cli_preferences (conversation_id, engine, effort) "
        "SELECT conversation_id, engine, 'medium' FROM cli_turns "
        "WHERE engine IN ('claude', 'codex') "
        "AND id IN (SELECT MAX(id) FROM cli_turns GROUP BY conversation_id)"
    )


def downgrade() -> None:
    op.drop_table("room_cli_preferences")
