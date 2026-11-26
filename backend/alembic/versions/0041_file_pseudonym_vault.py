"""Store file pseudonym maps inside the owning room's local database."""

import sqlalchemy as sa

from alembic import op

revision = "0041_file_pseudonym_vault"
down_revision = "0040_schedule_proposals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "file_pseudonym_vaults",
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("file_pseudonym_vaults")
