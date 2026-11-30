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
import time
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


def story_masking(masked, original, vault):
    from pipeline.file_pseudonyms import TOKEN

    total = 0
    protected = 0
    for name, nodes in original.items():
        for (path, _, before), (_, _, after) in zip(nodes, masked[name], strict=True):
            if path.endswith("}t") or re.search(r"}t\[\d+\]$", path):
                total += len(before or "")
                protected += sum(
                    len(vault.entries[m[0]]) for m in TOKEN.finditer(after or "")
                )
    return [protected, total]


def with_probe(data, fmt):
    from lxml import etree

    word = fmt == ".docx"
    part = "word/document.xml" if word else "Contents/section0.xml"
    ns = (
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        if word
        else "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
    )
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
        for info in source.infolist():
            raw = source.read(info)
            if info.filename == part:
                root = etree.fromstring(raw)
                paragraph = next(root.iter(ns + "p"))
                run = etree.SubElement(paragraph, ns + ("r" if word else "run"))
                if not word:
                    run.set("charPrIDRef", "0")
                field = etree.SubElement(run, ns + "t")
                if word:
                    field.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                field.text = " 담당자 김민수에게 연락하세요. 010-0000-9876"
                raw = etree.tostring(root, encoding="utf-8")
            target.writestr(info, raw)
        target.comment = source.comment
    return output.getvalue()


def residue(data, groups, vault):
    with ZipFile(io.BytesIO(data)) as archive:
        payloads = [archive.comment]
        for info in archive.infolist():
            payloads.extend(
                (info.filename.encode(), info.extra, info.comment, archive.read(info))
            )
        encodings = ("utf-8", "utf-16-le", "utf-16-be")
        # Random opaque tokens can coincidentally contain short source fragments.
        token_pattern = b"|".join(
            re.escape(token.encode(codec))
            for token in vault.entries
            for codec in encodings
        )
        pieces = payloads
        if token_pattern:
            pattern = re.compile(token_pattern)
            pieces = [
                piece
                for payload in payloads
                for piece in pattern.split(payload)
                if piece
            ]
        counts = {}
        for encoding in encodings:
            counts[encoding] = [
                sum(
                    any(term.encode(encoding) in piece for piece in pieces)
                    for term in group
                )
                for group in groups
            ]
        return counts


def measure(args):
    from app.schemas.file_pseudonyms import FileProtectionInput
    from app.services.pii.file_pseudonyms import _operate
    from pipeline.file_pseudonyms import FileProtectionError, Vault, formats

    if os.environ.get("POOKA_BUNDLED_VEILKIT") == "1":
        from pipeline.privacy import rules
        from veilkit import detect_pii

        rules.detect_pii = detect_pii

    assert Path(formats.__file__).resolve().is_relative_to(args.backend)
    manifest = json.loads((ROOT / "docs/validation/word-hwpx-corpus.json").read_text())
    issued = {"docx": [], "hwpx": []}
    unexpected = []
    assert len(manifest) == 20
    for name, entry in manifest.items():
        assert hashlib.sha256((args.corpus / name).read_bytes()).hexdigest() == entry["sha256"]
    for name, entry in manifest.items():
        digest = entry["sha256"]
        file = args.corpus / name
        data = file.read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
        vault = Vault()

        def operate(action, content, fmt=file.suffix[1:], room=vault):
            request = FileProtectionInput(operation=action, format=fmt, data="")
            return _operate(request, content, room, {})

        metrics = {}
        started = time.perf_counter()
        try:
            copy, _ = operate("mask", data)
        except FileProtectionError as error:
            metrics["mask_seconds"] = time.perf_counter() - started
            assert not vault.entries
            status = first_block(error)
        else:
            metrics["mask_seconds"] = time.perf_counter() - started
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
            metrics["masked_characters"] = story_masking(masked, original, vault)
            values = set(vault.entries.values())
            fragments = {
                part
                for value in values
                if len(value) > 3
                for part in (value[:3], value[-3:])
            }
            metrics["vault_terms"] = [len(values), len(fragments)]
            metrics["vault_literal_hits"] = residue(copy, (values, fragments), vault)
            probe = with_probe(data, file.suffix)
            room = Vault()
            try:
                probe_copy, _ = operate("mask", probe, room=room)
            except FileProtectionError as error:
                assert not room.entries
                metrics["probe_blocked"] = first_block(error)
                probe_copy = None
            if probe_copy is not None:
                operate("verify", probe_copy, room=room)
                probe_restored, report = operate("restore", probe_copy, room=room)
                assert report.unresolved == 0 and content_snapshot(
                    probe_restored
                ) == content_snapshot(probe)
                metrics["probe_residue"] = residue(
                    probe_copy, (("김민수", "010-0000-9876"), ("민수", "0000-9876")), room
                )
            status = "issued"
        assert hashlib.sha256(file.read_bytes()).hexdigest() == digest
        if (status == "issued") != (entry["expect"] == "issued"):
            unexpected.append(name)
        print(json.dumps([name, status, metrics], ensure_ascii=False), flush=True)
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
    wheels = parser.add_mutually_exclusive_group()
    wheels.add_argument("--release-veilkit-stage", type=Path)
    wheels.add_argument("--veilkit-stage", type=Path)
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
        wheel_stage = args.veilkit_stage or args.release_veilkit_stage
        if wheel_stage is not None:
            stage = wheel_stage.resolve(strict=True)
            env["PYTHONPATH"] += os.pathsep + str(stage)
            env["POOKA_BUNDLED_VEILKIT"] = "1"
            if args.veilkit_stage is not None:
                env["POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST"] = str(stage / "veilkit-bundle.json")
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
