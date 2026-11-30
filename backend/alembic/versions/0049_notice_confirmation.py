"""Record room detachments and request confirmation of pre-registry notice bytes."""

import hashlib
import json
from uuid import UUID

import sqlalchemy as sa

from alembic import op
from app.core.config import settings

revision = "0049_notice_confirmation"
down_revision = "0048_notice_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("monitor_rules", sa.Column("pending_notice_pins", sa.JSON()))
    op.add_column(
        "notice_registration_events",
        sa.Column("detached", sa.JSON(), nullable=False, server_default="[]"),
    )
    db = op.get_bind()
    rules = db.exec_driver_sql(
        "SELECT id, conversation_id, task FROM monitor_rules WHERE notice_pins IS NULL OR notice_pins = 'null'"
    ).all()
    root = settings.MEDIA_DIR.resolve()
    for rule, room, task in rules:
        scope = (json.loads(task or "null") or {}).get("notice_scope")
        if not scope:
            continue
        ids = scope.get("source_ids", [])
        pins = {}
        for fid in ids:
            key = db.exec_driver_sql(
                "SELECT f.storage_path FROM chat_files f JOIN messages m ON m.id=f.message_id "
                "JOIN conversations c ON c.id=m.conversation_id WHERE f.id=? AND c.id=? AND c.user_id=f.user_id",
                (UUID(fid).hex, room),
            ).scalar()
            if key:
                try:
                    file = (root / key).resolve()
                    if file.is_relative_to(root) and file.is_file():
                        with file.open("rb") as stream:
                            pins[fid] = hashlib.file_digest(stream, "sha256").hexdigest()
                except (OSError, RuntimeError):
                    pass
        db.exec_driver_sql(
            "UPDATE monitor_rules SET notice_pins=?, pending_notice_pins=? WHERE id=?",
            (json.dumps(pins), json.dumps(ids), rule),
        )


def downgrade() -> None:
    op.drop_column("notice_registration_events", "detached")
    op.drop_column("monitor_rules", "pending_notice_pins")
