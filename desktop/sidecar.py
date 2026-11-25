"""Desktop-only entry point. The parent receives the bound port and local profile over its pipe."""

import asyncio
import json
import os
import secrets
import socket
import sys
from threading import Thread
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path.cwd()))
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from starlette.responses import PlainTextResponse

from app.core.security import create_access_token, create_refresh_token
from app.db.models.user import User
from app.db.session import get_db_context
from app.main import app


async def main():
    token = os.environ.pop("AGENT_KIT_SESSION").encode()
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
        access, refresh = create_access_token(user.id), create_refresh_token(user.id)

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
        if scope["type"] == "lifespan":

            async def report_ready(message):
                await send(message)
                if message["type"] == "lifespan.startup.complete":
                    print(
                        "AGENTKIT_READY "
                        + json.dumps(
                            {
                                "port": listener.getsockname()[1],
                                "access": access,
                                "refresh": refresh,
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
            # EOF also arrives if Electron crashes. Leave durable checkpoints for the next launch.
            os.read(sys.stdin.fileno(), 1)
            server.should_exit = True

        Thread(target=follow_parent, daemon=True).start()
        await server.serve(sockets=[listener])


if __name__ == "__main__":
    asyncio.run(main())
