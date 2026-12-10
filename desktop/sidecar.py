"""Desktop-only entry point. The parent receives the bound port and local profile over its pipe."""

import asyncio
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from threading import Thread

os.environ["ORT_DISABLE_TELEMETRY"] = "1"
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path.cwd()))

runtime_dir = Path(__file__).resolve().parent
release_manifest = runtime_dir / "desktop-release.json"
os.environ.pop("POOKA_DESKTOP_RELEASE_MANIFEST", None)
if release_manifest.is_file():
    os.environ["POOKA_DESKTOP_RELEASE_MANIFEST"] = str(release_manifest)

veilkit_manifest = runtime_dir / "veilkit-bundle.json"
os.environ.pop("POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST", None)
if veilkit_manifest.is_file():
    from veilkit import detect_pii

    from pipeline.privacy import rules

    os.environ["POOKA_BUNDLED_VEILKIT"] = "1"
    rules.detect_pii = detect_pii
    if json.loads(veilkit_manifest.read_text(encoding="utf-8")).get("officeKnownValues") is True:
        os.environ["POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST"] = str(veilkit_manifest)

bundled_ner = runtime_dir / "korean-ner" / "manifest.json"
if bundled_ner.is_file() and not (
    os.environ.get("DOCUMENT_NER_MANIFEST") or os.environ.get("DOCUMENT_NER_MANIFEST_SHA256")
):
    os.environ["POOKA_BUNDLED_NER_MANIFEST"] = str(bundled_ner)

# NER inference runs in an isolated worker subprocess (ner_worker.py) that loads ONNX Runtime
# on its own main thread and exits on idle, so the sidecar keeps zero ML libraries resident.


def _head_migration_revision(versions_dir: Path) -> str | None:
    """Resolve the single Alembic head revision without importing Alembic into this process."""
    import ast

    if not versions_dir.is_dir():
        return None
    revs: set[str] = set()
    parents: set[str] = set()
    for path in versions_dir.glob("*.py"):
        if path.name.startswith("_"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError, ValueError):
            return None
        rev: str | None = None
        down_seen = False
        down_values: list[str] = []
        for node in tree.body:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ):
                name, value = node.targets[0].id, node.value
            elif (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.value is not None
            ):
                name, value = node.target.id, node.value
            else:
                continue
            if name == "revision":
                if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value:
                    rev = value.value
                else:
                    return None
            elif name == "down_revision":
                down_seen = True
                if isinstance(value, ast.Constant) and value.value is None:
                    down_values = []
                elif isinstance(value, ast.Constant) and isinstance(value.value, str):
                    down_values = [value.value]
                elif isinstance(value, (ast.Tuple, ast.List)) and all(
                    isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                    for elt in value.elts
                ):
                    down_values = [elt.value for elt in value.elts]
                else:
                    return None
        if rev is None or not down_seen:
            return None
        revs.add(rev)
        parents.update(down_values)
    heads = revs - parents
    return next(iter(heads)) if len(heads) == 1 else None


def _ensure_migrated() -> None:
    """Run Alembic in a short-lived subprocess only when the database is behind head."""
    db_path = Path(os.environ["SQLITE_DB_PATH"])
    head = _head_migration_revision(Path.cwd() / "alembic" / "versions")
    if head and db_path.is_file():
        try:
            with closing(sqlite3.connect(db_path)) as conn:
                rows = conn.execute("SELECT version_num FROM alembic_version").fetchall()
            if rows == [(head,)]:
                return
        except sqlite3.Error:
            pass
    kwargs = {"stdin": subprocess.DEVNULL, "check": True}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run([sys.executable, "-B", "-m", "alembic", "upgrade", "head"], **kwargs)


import uvicorn
from sqlalchemy import select
from starlette.responses import PlainTextResponse

from app.core.security import create_access_token, create_refresh_token
from app.db.models.user import User
from app.db.session import get_db_context
from app.main import app


async def main():
    token = os.environ.pop("AGENT_KIT_SESSION").encode()
    _ensure_migrated()
    async with get_db_context() as db:
        email = "desktop@pooka.example"
        legacy_email = "desktop@agentkit.example"
        preferred = (
            legacy_email
            if Path(os.environ["SQLITE_DB_PATH"]).name == "agent_kit.sqlite3"
            else email
        )
        user = await db.scalar(
            select(User)
            .where(User.email.in_([email, legacy_email]))
            .order_by((User.email == preferred).desc())
            .limit(1)
        )
        if user is None:
            user = User(
                email=email,
                full_name="내 작업 공간",
            )
            db.add(user)
            await db.flush()
        user_id = user.id

    def issue_tokens() -> dict[str, str]:
        return {
            "access": create_access_token(user_id),
            "refresh": create_refresh_token(user_id),
        }

    async def guarded(scope, receive, send):
        if scope["type"] in {"http", "websocket"}:
            received = dict(scope["headers"]).get(b"x-agent-kit-session", b"")
            if not secrets.compare_digest(received, token):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send)
                return
        if scope["type"] == "lifespan":

            async def report_ready(message):
                await send(message)
                if message["type"] == "lifespan.startup.complete":
                    print(
                        "AGENTKIT_READY "
                        + json.dumps(
                            {
                                "port": listener.getsockname()[1],
                                **issue_tokens(),
                            }
                        ),
                        flush=True,
                    )

            await app(scope, receive, report_ready)
        else:
            await app(scope, receive, send)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(guarded, access_log=False, log_level="warning"))

        def follow_parent():
            # Parent pipe EOF also stops the sidecar after a shell crash.
            os.read(sys.stdin.fileno(), 1)
            server.should_exit = True

        Thread(target=follow_parent, daemon=True).start()
        await server.serve(sockets=[listener])


if __name__ == "__main__":
    asyncio.run(main())
