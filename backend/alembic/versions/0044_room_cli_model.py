import sqlalchemy as sa

from alembic import op

revision = "0044_room_cli_model"
down_revision = "0043_cli_turn_started"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("room_cli_preferences", sa.Column("model", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("room_cli_preferences", "model")
