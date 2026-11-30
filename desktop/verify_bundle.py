"""Check the staged document runtime using only disposable local workspaces."""

import asyncio
import json
import os
import runpy
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory


async def verify_tools(
    bundle: Path, workspace: Path, fixtures: Path, *, bundle_archify: bool
) -> None:
    # The staged sidecar sets the app import path before loading its packaged services.
    runpy.run_path(str(bundle / "sidecar.py"))
    from app.services.diagram.facade import get_diagram_service
    from app.services.diagram.spec import DIAGRAM_TYPES, load_example
    from app.services.kordoc import extract_hancom_text
    from app.services.pii.file_keysets import _KeysetCipher
    from app.services.protected_runtime.ner import ner_spans
    from pipeline.file_pseudonyms.known_values import matcher_factory
    from pipeline.privacy.rules import detect_pii

    metadata = json.loads((bundle / "veilkit-bundle.json").read_text(encoding="utf8"))
    if (
        version("veilkit") != metadata["version"]
        or detect_pii.__module__ != "veilkit._detection"
        or (matcher_factory(".docx") is not None) != (metadata.get("officeKnownValues") is True)
    ):
        raise RuntimeError(
            "The staged POOKA detector must run the pinned VeilKit wheel"
        )
    from app.services.pii._veilkit_keyset_crypto import _KeysetCipher as PreviousCipher

    key = b"k" * 32
    salt = b"s" * 32
    values = ((1, "합성 연락처"),)
    incoming = PreviousCipher(key, salt)
    staged = _KeysetCipher(key, salt)
    if (
        _KeysetCipher.__module__ != "veilkit._keyset_crypto"
        or staged.open("room:1", incoming.seal("room:1", values)) != values
        or incoming.open("room:1", staged.seal("room:1", values)) != values
    ):
        raise RuntimeError(
            "The staged VeilKit keyset cannot read or write the prior wire format"
        )
    if (bundle / "korean-ner").is_dir():
        ner_spans("합성 문서의 개인정보 보호를 확인합니다.")

    diagram = get_diagram_service()
    if bundle_archify:
        for kind in DIAGRAM_TYPES:
            diagram.reference(kind)
        sample = load_example(Path(os.environ["ARCHIFY_DIR"]), "architecture")
        result = await diagram.render(workspace, "architecture", sample, "bundle-smoke")
        if not (result.ok and result.html and result.svg):
            raise RuntimeError(
                f"Bundled Archify could not render and export SVG: {result.message}"
            )
        if any(
            (workspace / name).stat().st_size == 0 for name in (result.html, result.svg)
        ):
            raise RuntimeError("Bundled Archify generated an empty file")
        print("Verified packaged Archify reference, rendering and SVG export")
    elif diagram.available:
        raise RuntimeError("Archify resolved in a bundle without the runtime")

    for file_type in ("hwp", "hwpx"):
        text = await extract_hancom_text(
            (fixtures / f"notice.{file_type}").read_bytes(), file_type
        )
        if not text or "15000" not in text:
            raise RuntimeError(
                f"Bundled kordoc did not extract the sample {file_type} document"
            )


def main(bundle: Path) -> None:
    fixtures = Path(__file__).resolve().parents[1] / "backend/tests/fixtures/documents"
    bin_dir = bundle / "backend/.bin"
    bundle_archify = (bin_dir / "archify").is_dir()
    with TemporaryDirectory(prefix="pooka-verify-bundle-") as directory:
        temporary = Path(directory)
        os.environ.update(
            NODE_BIN=str(bundle / ("node.exe" if os.name == "nt" else "node")),
            ARCHIFY_DIR=str(bin_dir / "archify"),
            ARCHIFY_ENABLED=str(bundle_archify).lower(),
            ARCHIFY_QUALITY="standard",
            KORDOC_DIR=str(bin_dir / "kordoc"),
            KORDOC_ENABLED="true",
            MEDIA_DIR=str(temporary / "media"),
            OFFICE_WORKSPACE_DIR=str(temporary / "workspaces"),
            SQLITE_DB_PATH=str(temporary / "smoke.sqlite3"),
        )
        asyncio.run(
            verify_tools(
                bundle, temporary / "diagram", fixtures, bundle_archify=bundle_archify
            )
        )
    print("Verified packaged kordoc HWP/HWPX extraction")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
