"""Token usage that API key runners report for each saved chat turn."""

import sqlalchemy as sa

from alembic import op

revision = "0057_api_turn_usage"
down_revision = "0056_runtime_default_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_turn_usage",
        sa.Column(
            "turn_id",
            sa.Integer(),
            sa.ForeignKey("cli_turns.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("engine", sa.String(16), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("api_turn_usage_conversation_id_idx", "api_turn_usage", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("api_turn_usage_conversation_id_idx", table_name="api_turn_usage")
    op.drop_table("api_turn_usage")
