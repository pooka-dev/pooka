#!/usr/bin/env python3
"""Measure the selected checkout against the fixed public Word and HWPX inputs."""

import argparse
import hashlib
import io
import json
import linecache
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIGEST = "61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0"


def first_block(error):
    from lxml.etree import QName

    trace = error.__traceback__
    part = "package"
    while trace:
        frame = trace.tb_frame
        context = frame.f_locals
        function = frame.f_code.co_name
        if function == "_parts":
            part = context.get("name", "package")
        if function == "_xml":
            node = context.get("node")
            if node is not None:
                instruction = linecache.getline(
                    frame.f_code.co_filename, trace.tb_lineno
                ).strip()
                if instruction.startswith(
                    ("inspect_structure(uri", "inspect_structure(prefix")
                ):
                    return f"{part} / {QName(node).localname} namespace"
                key = context.get("key")
                field = (
                    "@" + QName(key).localname
                    if key is not None and key in node.attrib
                    else ""
                )
                return f"{part} / {QName(node).localname}{field}"
        trace = trace.tb_next
    return f"{part} / {error}"


def content_snapshot(data):
    from lxml import etree

    tags = {
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + local
        for local in (
            "p",
            "r",
            "t",
            "tbl",
            "tr",
            "tc",
            "commentRangeStart",
            "commentRangeEnd",
        )
    } | {
        "{http://www.hancom.co.kr/hwpml/2011/paragraph}" + local
        for local in ("p", "run", "t", "tbl", "tr", "tc")
    }
    result = {}
    with ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if re.fullmatch(
                r"(word/(document|header\d+|footer\d+|comments)|Contents/section\d+)\.xml",
                name,
            ):
                root = etree.fromstring(
                    archive.read(name),
                    etree.XMLParser(no_network=True, resolve_entities=False),
                )
                result[name] = [
                    (
                        root.getroottree().getelementpath(node),
                        dict(node.attrib),
                        node.text,
                    )
                    for node in root.iter()
                    if node.tag in tags
                ]
    return result


def measure(args):
    from app.schemas.file_pseudonyms import FileProtectionInput
    from app.services.pii.file_pseudonyms import _operate
    from pipeline.file_pseudonyms import FileProtectionError, Vault, formats

    assert Path(formats.__file__).resolve().is_relative_to(args.backend)
    manifest = json.loads((ROOT / "docs/validation/word-hwpx-corpus.json").read_text())
    issued = {"docx": [], "hwpx": []}
    unexpected = []
    for name, entry in manifest.items():
        digest = entry["sha256"]
        file = args.corpus / name
        data = file.read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
        vault = Vault()

        def operate(action, content, fmt=file.suffix[1:], room=vault):
            request = FileProtectionInput(operation=action, format=fmt, data="")
            return _operate(request, content, room, {})

        try:
            copy, _ = operate("mask", data)
        except FileProtectionError as error:
            assert not vault.entries
            status = first_block(error)
        else:
            assert copy
            operate("verify", copy)
            recovered, report = operate("restore", copy)
            assert recovered and report.unresolved == 0
            original = content_snapshot(data)
            masked = content_snapshot(copy)
            assert original == content_snapshot(recovered)
            assert original.keys() == masked.keys()
            for part, nodes in original.items():
                assert [p for p, _, _ in nodes] == [p for p, _, _ in masked[part]]
            issued[file.suffix[1:]].append(name)
            status = "issued"
        assert hashlib.sha256(file.read_bytes()).hexdigest() == digest
        if (status == "issued") != (entry["expect"] == "issued"):
            unexpected.append(name)
        print(json.dumps([name, status], ensure_ascii=False), flush=True)
    print(
        json.dumps(
            {
                "issued": {ext: len(names) for ext, names in issued.items()},
                "unexpected": unexpected,
            },
            ensure_ascii=False,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--ner-manifest", type=Path, required=True)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        measure(args)
        return
    ner = args.ner_manifest.resolve(strict=True)
    if hashlib.sha256(ner.read_bytes()).hexdigest() != DIGEST:
        parser.error("Incorrect model manifest")
    backend = args.backend.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="word-hwpx-") as home:
        env = {
            "HOME": home,
            "TMPDIR": home,
            "PATH": os.defpath,
            "ORT_DISABLE_TELEMETRY": "1",
            "DOCUMENT_NER_MANIFEST": str(ner),
            "DOCUMENT_NER_MANIFEST_SHA256": DIGEST,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(backend),
        }
        subprocess.run(
            [
                "sandbox-exec",
                "-p",
                "(version 1) (allow default) (deny network*)",
                sys.executable,
                __file__,
                "--worker",
                "--corpus",
                str(args.corpus.resolve()),
                "--backend",
                str(backend),
                "--ner-manifest",
                str(ner),
            ],
            cwd=backend,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    main()
