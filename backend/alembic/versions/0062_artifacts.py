"""Add artifacts and artifact_versions tables (Phase 2, F2).

Revision ID: 0062_artifacts
Revises: 0061_chat_workspaces
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0062_artifacts"
down_revision = "0061_chat_workspaces"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("exported_filename", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("artifacts_conversation_id_idx", "artifacts", ["conversation_id"], unique=False)

    op.create_table(
        "artifact_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(length=32), nullable=False, server_default="assistant"),
        sa.Column("rel_path", sa.String(length=512), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evicted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["artifact_id"], ["artifacts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("artifact_id", "version", name="uq_artifact_version"),
    )
    op.create_index(
        "artifact_versions_artifact_id_idx", "artifact_versions", ["artifact_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("artifact_versions_artifact_id_idx", table_name="artifact_versions")
    op.drop_table("artifact_versions")
    op.drop_index("artifacts_conversation_id_idx", table_name="artifacts")
    op.drop_table("artifacts")
