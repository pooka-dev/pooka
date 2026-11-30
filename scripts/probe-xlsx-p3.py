#!/usr/bin/env python3
"""Run synthetic integration probes with the pinned local Korean NER and no network."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_NER_DIGEST = "61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0"
_TESTS = (
    "metadata_rebuild or unknown_application_cannot_disable_author_masking "
    "or header_rejects_leak_matrix"
)


def _run_worker(suite: str) -> None:
    from pipeline.file_pseudonyms import formats

    print(f"Product module: {formats.__file__}", flush=True)
    expected = Path.cwd() / "pipeline" / "file_pseudonyms" / "formats.py"
    if Path(formats.__file__).resolve() != expected.resolve():
        raise RuntimeError("The worker did not import the requested backend.")
    if suite == "p3a":
        from xlsx_probes import p3a

        p3a.main()
    elif suite == "p2":
        from xlsx_probes import p2

        p2.main()
    else:
        import pytest

        raise SystemExit(
            pytest.main(
                [
                    "-p",
                    "no:cacheprovider",
                    "-q",
                    "tests/test_file_pseudonyms.py",
                    "-k",
                    _TESTS,
                ]
            )
        )


def main() -> None:
    if sys.argv[1:2] == ["_probe"]:
        _run_worker(sys.argv[2])
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ner-manifest", type=Path, required=True)
    parser.add_argument(
        "--backend", type=Path, default=Path(__file__).resolve().parents[1] / "backend"
    )
    parser.add_argument(
        "--suite", choices=("p3a", "p2", "regressions"), action="append"
    )
    args = parser.parse_args()
    sandbox = shutil.which("sandbox-exec")
    if not sandbox:
        parser.error("macOS sandbox-exec is required to block network access")
    manifest = args.ner_manifest.resolve(strict=True)
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != _NER_DIGEST:
        parser.error("NER manifest SHA-256 does not match the pinned model")
    backend = args.backend.resolve(strict=True)
    for suite in args.suite or ("p3a", "p2", "regressions"):
        print(f"== {suite} ==", flush=True)
        with tempfile.TemporaryDirectory(prefix="pooka-xlsx-probes-") as workspace:
            root = Path(workspace).resolve()
            for name in ("home", "tmp"):
                (root / name).mkdir()
            env = {
                "PATH": os.defpath,
                "HOME": str(root / "home"),
                "TMPDIR": str(root / "tmp"),
                "PYTHONPATH": str(backend),
                "PYTHONDONTWRITEBYTECODE": "1",
                "ORT_DISABLE_TELEMETRY": "1",
                "DOCUMENT_NER_MANIFEST": str(manifest),
                "DOCUMENT_NER_MANIFEST_SHA256": _NER_DIGEST,
                "POOKA_PINNED_NER_TEST_MANIFEST": str(manifest),
                "DEBUG": "false",
            }
            subprocess.run(
                [
                    sandbox,
                    "-p",
                    "(version 1) (allow default) (deny network*)",
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "_probe",
                    suite,
                ],
                cwd=backend,
                env=env,
                check=True,
            )


if __name__ == "__main__":
    main()
