#!/usr/bin/env python3
"""Compare two local source revisions on the hash-pinned umya XLSX corpus."""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile

_MANIFEST_COMMIT = "3205af4"
_CORPUS_MANIFEST = "docs/validation/xlsx-editor-parts-umya.md"
_NER_DIGEST = "61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0"
_EXTRA_SAMPLE = "issue_200.xlsx"
_EXTRA_DIGEST = "32e512823df1400714f025128e6184a1fa822fdc03a68139c5c01ed90c288e97"
_SPREADSHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_WORKSHEET = re.compile(r"xl/worksheets/sheet[0-9]+\.xml")
_SAFE_PART = re.compile(
    r"\[(xl/(?:metadata\.xml|calcChain\.xml|workbook\.xml#absPath"
    r"|printerSettings/printerSettings[0-9]+\.bin"
    r"|worksheets/_rels/sheet[0-9]+\.xml\.rels))\]\Z"
)


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _cells(archive: ZipFile) -> dict[str, list]:
    from lxml import etree

    return {
        name: [
            (
                dict(cell.attrib),
                [(child.tag, dict(child.attrib), child.text) for child in cell],
            )
            for cell in etree.fromstring(archive.read(name)).iter(_SPREADSHEET + "c")
        ]
        for name in archive.namelist()
        if _WORKSHEET.fullmatch(name)
    }


def _blocked_at(error: Exception) -> str:
    if part := _SAFE_PART.search(str(error)):
        return part[1]
    reasons = []
    trace = error.__traceback__
    while trace is not None:
        frame = trace.tb_frame
        function = frame.f_code.co_name
        if function == "_xml":
            from lxml import etree

            node = frame.f_locals.get("node")
            if node is not None:
                key = frame.f_locals.get("key")
                attribute = etree.QName(key).localname if key in node.attrib else None
                location = etree.QName(node).localname
                reasons.append(f"{location}@{attribute}" if attribute else location)
        elif function in {
            "_check_xlsx_optional_references",
            "_prepare_xlsx_optional_parts",
            "_calc_chain",
            "_xlsx_inactive_label_ids",
        }:
            reasons.append(function)
        trace = trace.tb_next
    return " / ".join(reasons) or type(error).__name__


def _assert_roundtrip(
    source: bytes, copy: bytes, restored: bytes, removed: tuple[str, ...]
) -> None:
    with (
        ZipFile(io.BytesIO(source)) as original,
        ZipFile(io.BytesIO(restored)) as recovered,
    ):
        assert _cells(original) == _cells(recovered)
        discarded = {name for name in removed if name in original.namelist()}
        original_binaries = [
            original.read(name)
            for name in discarded
            if name.startswith(("docProps/thumbnail.", "xl/printerSettings/"))
        ]
    for artifact in (copy, restored):
        with ZipFile(io.BytesIO(artifact)) as output:
            assert not discarded.intersection(output.namelist())
            assert not output.comment
            for info in output.infolist():
                assert not info.comment and not info.extra
                data = output.read(info)
                assert all(
                    binary not in data and base64.b64encode(binary) not in data
                    for binary in original_binaries
                    if binary
                )


def _measure(scratch: Path, manifest: Path, *, printer_policy: str) -> dict:
    from app.core.config import settings
    from app.schemas.file_pseudonyms import FileProtectionInput
    from app.services.pii.file_pseudonyms import _operate
    from pipeline.file_pseudonyms import (
        FileProtectionError,
        Vault,
        formats,
        mask,
        restore,
        verify,
    )

    backend = scratch / "backend"
    if not Path(formats.__file__).resolve().is_relative_to(backend):
        raise RuntimeError("The worker did not load the selected revision.")
    if printer_policy != "default":
        if not hasattr(settings, "FILE_PSEUDONYMS_REMOVE_XLSX_PRINTER_SETTINGS"):
            raise RuntimeError(
                "The selected revision does not offer a printer policy override."
            )
        settings.FILE_PSEUDONYMS_REMOVE_XLSX_PRINTER_SETTINGS = (
            printer_policy == "strip"
        )
    operations = {
        name: FileProtectionInput(operation=name, format="xlsx", data="")
        for name in ("mask", "verify", "restore")
    }
    results = {}
    for name, expected in sorted(json.loads(manifest.read_text()).items()):
        entry = scratch.parent / "corpus" / name
        data = entry.read_bytes()
        if _digest(data) != expected:
            raise RuntimeError(f"Input SHA-256 mismatch for {name}.")
        vault = Vault()
        stage = "mask"
        try:
            copy, report = _operate(operations["mask"], data, vault, {})
            assert copy
            stage = "verify"
            verified, _ = _operate(operations["verify"], copy, vault, {})
            assert verified is None
            stage = "restore"
            recovered, recovery = _operate(operations["restore"], copy, vault, {})
            assert (
                recovered
                and recovery.unresolved == 0
                and report.changed == recovery.changed
            )
            _assert_roundtrip(data, copy, recovered, report.removed_parts)
            results[name] = {"issued": True, "removed_parts": report.removed_parts}
        except FileProtectionError as error:
            if stage != "mask":
                raise
            assert not vault.entries
            results[name] = {"issued": False, "blocked_at": _blocked_at(error)}
        assert _digest(entry.read_bytes()) == expected

    extra = scratch.parent / "corpus" / _EXTRA_SAMPLE
    data = extra.read_bytes()
    assert _digest(data) == _EXTRA_DIGEST
    vault = Vault()

    def empty_detector(_: str) -> list[tuple[int, int]]:
        return []

    try:
        copy, report = mask(data, ".xlsx", detect=empty_detector, vault=vault)
    except FileProtectionError as error:
        extra_result = {"issued": False, "blocked_at": _blocked_at(error)}
    else:
        verify(copy, ".xlsx", detect=empty_detector, vault=vault)
        restored, recovery = restore(copy, ".xlsx", vault=vault)
        assert recovery.unresolved == 0
        _assert_roundtrip(data, copy, restored, report.removed_parts)
        extra_result = {"issued": True}
    assert _digest(extra.read_bytes()) == _EXTRA_DIGEST
    return {"files": results, "empty_detector_probe": {_EXTRA_SAMPLE: extra_result}}


def _run_revision(
    repo: Path, ref: str, scope: Path, sandbox: str, ner: Path, printer_policy: str
) -> tuple[str, dict]:
    sha = _git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    scope.mkdir()
    with (scope / "sources.tar").open("w+b") as source:
        subprocess.run(
            ["git", "-C", str(repo), "archive", sha, "backend"],
            stdout=source,
            check=True,
        )
        source.seek(0)
        with tarfile.open(fileobj=source) as archive:
            archive.extractall(scope, filter="data")
    for folder in ("home", "tmp"):
        (scope / folder).mkdir()
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(scope / "home"),
        "TMPDIR": str(scope / "tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(scope / "backend"),
        "DEBUG": "false",
        "ORT_DISABLE_TELEMETRY": "1",
        "DOCUMENT_NER_MANIFEST": str(ner),
        "DOCUMENT_NER_MANIFEST_SHA256": _NER_DIGEST,
    }
    result = subprocess.check_output(
        [
            sandbox,
            "-p",
            "(version 1) (allow default) (deny network*)",
            sys.executable,
            str(Path(__file__).resolve()),
            "_measure",
            str(scope),
            printer_policy,
        ],
        cwd=scope / "backend",
        env=env,
        text=True,
    )
    return sha, json.loads(result)


def main() -> None:
    if sys.argv[1:2] == ["_measure"]:
        scope = Path(sys.argv[2])
        print(
            json.dumps(
                _measure(
                    scope, scope.parent / "manifest.json", printer_policy=sys.argv[3]
                )
            )
        )
        return

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument(
        "--baseline", required=True, help="Git ref for the baseline branch combination"
    )
    parser.add_argument(
        "--candidate",
        required=True,
        help="Git ref for the candidate branch combination",
    )
    parser.add_argument(
        "--corpus",
        required=True,
        type=Path,
        help="umya 3.1.1 tests/test_files directory",
    )
    parser.add_argument("--ner-manifest", required=True, type=Path)
    parser.add_argument(
        "--printer-policy", choices=("default", "strip", "block"), default="default"
    )
    args = parser.parse_args()
    sandbox = shutil.which("sandbox-exec")
    if not sandbox:
        parser.error("macOS sandbox-exec is required to block network access")
    ner = args.ner_manifest.resolve(strict=True)
    if _digest(ner.read_bytes()) != _NER_DIGEST:
        parser.error("NER manifest SHA-256 does not match the pinned model")
    text = _git(args.repo, "show", f"{_MANIFEST_COMMIT}:{_CORPUS_MANIFEST}")
    hashes = dict(
        re.findall(r"\| `tests/test_files/([\w.-]+\.xlsx)` \| `([0-9a-f]{64})`", text)
    )
    if len(hashes) != 32:
        parser.error("expected 32 SHA-256-pinned XLSX files")

    with tempfile.TemporaryDirectory(prefix="pooka-xlsx-measure-") as workspace:
        root = Path(workspace).resolve()
        (root / "manifest.json").write_text(json.dumps(hashes))
        corpus = root / "corpus"
        corpus.mkdir()
        for name, expected in {**hashes, _EXTRA_SAMPLE: _EXTRA_DIGEST}.items():
            data = (args.corpus / name).read_bytes()
            if _digest(data) != expected:
                parser.error(f"Input SHA-256 mismatch for {name}.")
            (corpus / name).write_bytes(data)
            (corpus / name).chmod(0o444)
        before_sha, before = _run_revision(
            args.repo,
            args.baseline,
            root / "baseline",
            sandbox,
            ner,
            args.printer_policy,
        )
        after_sha, after = _run_revision(
            args.repo,
            args.candidate,
            root / "candidate",
            sandbox,
            ner,
            args.printer_policy,
        )
        for name, expected in {**hashes, _EXTRA_SAMPLE: _EXTRA_DIGEST}.items():
            assert _digest((args.corpus / name).read_bytes()) == expected

    before_issued = {name for name, item in before["files"].items() if item["issued"]}
    after_issued = {name for name, item in after["files"].items() if item["issued"]}
    print(
        json.dumps(
            {
                "baseline": {"ref": before_sha, "issued": len(before_issued), **before},
                "candidate": {"ref": after_sha, "issued": len(after_issued), **after},
                "corpus_size": len(hashes),
                "newly_issued": sorted(after_issued - before_issued),
                "regressed": sorted(before_issued - after_issued),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
