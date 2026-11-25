import json
import os
import tempfile
from pathlib import Path

import click
import httpx

from app.commands import command
from app.core.config import settings
from app.services.protected_runtime.ner_bundle import default_bundle, install_bundle
from app.services.protected_runtime.privacy import ProtectionError


@command(
    "install-korean-ner", help="Install and verify the optional pinned KoELECTRA Korean PII model."
)
@click.option(
    "--destination",
    type=click.Path(path_type=Path, file_okay=False),
    help="Dedicated model bundle directory.",
)
def install_korean_ner(destination: Path | None) -> None:
    folder = destination or default_bundle(settings.MEDIA_DIR)
    try:
        profile, digest = install_bundle(folder)
        if destination is None:
            # The fixed marker preserves the operator's choice even if weights go missing.
            marker = folder.parent / "korean-ner.enabled"
            with tempfile.NamedTemporaryFile(dir=marker.parent, delete=False) as tmp:
                tmp.write(digest.encode())
            os.replace(tmp.name, marker)

    except (OSError, httpx.HTTPError, ProtectionError) as exc:
        raise click.ClickException(
            "Could not verify the model bundle. Check the network and the destination directory."
        ) from exc
    click.echo("DOCUMENT_NER_MANIFEST=" + json.dumps(str(profile), ensure_ascii=False))
    click.echo("DOCUMENT_NER_MANIFEST_SHA256=" + digest)
