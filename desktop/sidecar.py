"""Desktop-only entry point. The parent receives the bound port and local profile over its pipe."""

import asyncio
import json
import os
import secrets
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread

os.environ["ORT_DISABLE_TELEMETRY"] = "1"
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
    from pipeline.privacy import rules
    from veilkit import detect_pii

    os.environ["POOKA_BUNDLED_VEILKIT"] = "1"
    rules.detect_pii = detect_pii
    if json.loads(veilkit_manifest.read_text(encoding="utf-8")).get("officeKnownValues") is True:
        os.environ["POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST"] = str(veilkit_manifest)

bundled_ner = runtime_dir / "korean-ner" / "manifest.json"
if bundled_ner.is_file() and not (
    os.environ.get("DOCUMENT_NER_MANIFEST")
    or os.environ.get("DOCUMENT_NER_MANIFEST_SHA256")
):
    os.environ["POOKA_BUNDLED_NER_MANIFEST"] = str(bundled_ner)


import uvicorn
from alembic import command
from alembic.config import Config
from app.core.security import create_access_token, create_refresh_token
from app.db.models.user import User
from app.db.session import get_db_context
from app.main import app
from sqlalchemy import select
from starlette.responses import JSONResponse, PlainTextResponse


async def main():
    token = os.environ.pop("AGENT_KIT_SESSION").encode()
    native_key = os.environ.pop("POOKA_WEBKIT_SESSION_SECRET", "").encode()
    command.upgrade(Config("alembic.ini"), "head")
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
                onboarding_completed_at=datetime.now(UTC),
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
                    await PlainTextResponse("Forbidden", status_code=403)(
                        scope, receive, send
                    )
                return
        if (
            native_key
            and scope["type"] == "http"
            and scope["path"] == "/__pooka/desktop-session"
        ):
            presented_key = dict(scope["headers"]).get(b"x-pooka-native-key", b"")
            if not secrets.compare_digest(presented_key, native_key):
                await PlainTextResponse("Forbidden", status_code=403)(
                    scope, receive, send
                )
                return
            if scope["method"] != "POST":
                await PlainTextResponse("Method Not Allowed", status_code=405)(
                    scope, receive, send
                )
                return
            await JSONResponse(issue_tokens(), headers={"Cache-Control": "no-store"})(
                scope, receive, send
            )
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
                                **({} if native_key else issue_tokens()),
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
        server = uvicorn.Server(
            uvicorn.Config(guarded, access_log=False, log_level="warning")
        )

        def follow_parent():
            # Parent pipe EOF also stops the sidecar after a shell crash.
            os.read(sys.stdin.fileno(), 1)
            server.should_exit = True

        Thread(target=follow_parent, daemon=True).start()
        await server.serve(sockets=[listener])


if __name__ == "__main__":
    asyncio.run(main())
