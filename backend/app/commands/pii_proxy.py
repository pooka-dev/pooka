"""Opt-in local text proxy for terminal applications."""

import click
import uvicorn

from app.commands import command
from app.core.config import settings
from app.services.protected_runtime.privacy import ProtectionError
from app.services.protected_runtime.proxy import create_proxy


@command("pii-proxy", help="Serve the protected text-only terminal proxy on loopback.")
@click.option(
    "--engine",
    type=click.Choice(["local", "managed", "company"]),
    default="local",
    show_default=True,
)
@click.option("--port", type=click.IntRange(1, 65535), default=8893, show_default=True)
@click.option(
    "--allow-external",
    is_flag=True,
    help="Authorize the selected external endpoint for this proxy process.",
)
def pii_proxy(engine: str, port: int, allow_external: bool) -> None:
    try:
        proxy = create_proxy(
            engine=engine, key=settings.PII_PROXY_TOKEN, allow_external=allow_external
        )
    except ProtectionError as err:
        raise click.ClickException(err.message) from err
    uvicorn.run(
        proxy,
        host="127.0.0.1",
        port=port,
        access_log=False,
        proxy_headers=False,
        limit_concurrency=8,
    )
