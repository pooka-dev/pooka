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
import time
from pathlib import Path
from zipfile import ZipFile

from office_literal_audit import audit_matcher, literal_hits, logical_hits

_CORPUS_MANIFEST_BLOB = "8131db0b9695b1216ce8fa95f23dc967f45e1c5d"
_NER_DIGEST = "61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0"
_EXTRA_SAMPLE = "issue_200.xlsx"
_EXTRA_DIGEST = "32e512823df1400714f025128e6184a1fa822fdc03a68139c5c01ed90c288e97"
_SPREADSHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_WORKSHEET = re.compile(r"xl/worksheets/sheet[0-9]+\.xml")
_PATH_REFERENCE = re.compile(rb"pooka-xlsx-path-v1:[0-9a-f]{32}")
_OFFICE_REFERENCE = re.compile(rb"pooka-office-values-v1:[0-9a-f]{32}")
_SAFE_PART = re.compile(
    r"\[(xl/(?:metadata\.xml|calcChain\.xml|workbook\.xml#absPath"
    r"|printerSettings/printerSettings[0-9]+\.bin"
    r"|worksheets/_rels/sheet[0-9]+\.xml\.rels))\]\Z"
)
_SAFE_MEMBER = re.compile(
    r"(?:docProps/thumbnail\.(?:png|jpg|jpeg|emf|wmf)|docMetadata/LabelInfo\.xml"
    r"|xl/(?:calcChain\.xml|metadata\.xml|drawings/(?:drawing[0-9]+\.xml|vmlDrawing[0-9]+\.vml)"
    r"|tables/table[0-9]+\.xml|externalLinks/externalLink[0-9]+\.xml|comments[0-9]+\.xml)"
    r"|customXml/item[0-9]+\.xml)"
)


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _require(condition: bool, name: str, expectation: str) -> None:
    if not condition:
        raise RuntimeError(f"{name} failed the {expectation} check.")


def _read_xml(archive: ZipFile, name: str):
    from lxml import etree

    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True
    )
    return etree.fromstring(archive.read(name), parser)


def _xml_snapshot(element) -> tuple:
    return (
        element.tag,
        dict(element.attrib),
        element.text,
        tuple(_xml_snapshot(child) for child in element),
    )


def _cells(archive: ZipFile) -> dict[str, list[tuple]]:
    return {
        name: [
            _xml_snapshot(cell)
            for cell in _read_xml(archive, name).iter(_SPREADSHEET + "c")
        ]
        for name in archive.namelist()
        if _WORKSHEET.fullmatch(name)
    }


def _check_cells(
    name: str, original: ZipFile, issued: ZipFile, recovered: ZipFile
) -> dict:
    source, masked, restored = (
        _cells(archive) for archive in (original, issued, recovered)
    )
    _require(source.keys() == masked.keys() == restored.keys(), name, "worksheet names")
    formulas = cleared_caches = 0
    for sheet, cells in source.items():
        _require(
            len(cells) == len(masked[sheet]) == len(restored[sheet]), name, "cell count"
        )
        for before, copy, after in zip(
            cells, masked[sheet], restored[sheet], strict=True
        ):
            formula = [child for child in before[3] if child[0] == _SPREADSHEET + "f"]
            _require(
                before[1].get("r") == copy[1].get("r")
                and formula
                == [child for child in copy[3] if child[0] == _SPREADSHEET + "f"],
                name,
                "issued cell position and formulas",
            )
            formulas += len(formula)
            if before == after:
                continue
            without_cache = tuple(
                child for child in before[3] if child[0] != _SPREADSHEET + "v"
            )
            _require(
                len(formula) == 1
                and len(without_cache) + 1 == len(before[3])
                and after == (*before[:3], without_cache)
                and all(child[0] != _SPREADSHEET + "v" for child in copy[3]),
                name,
                "restored cell equality apart from a discarded formula cache",
            )
            cleared_caches += 1
    if cleared_caches:
        for archive in (issued, recovered):
            calc = _read_xml(archive, "xl/workbook.xml").findall(
                _SPREADSHEET + "calcPr"
            )
            _require(
                len(calc) == 1 and calc[0].get("fullCalcOnLoad") == "1",
                name,
                "workbook recalc after cache removal",
            )
    shared_strings = "xl/sharedStrings.xml"
    if shared_strings in original.namelist() or shared_strings in recovered.namelist():
        _require(
            shared_strings in original.namelist()
            and shared_strings in recovered.namelist()
            and _xml_snapshot(_read_xml(original, shared_strings))
            == _xml_snapshot(_read_xml(recovered, shared_strings)),
            name,
            "restored shared strings",
        )
    return {"formulas": formulas, "cleared_formula_caches": cleared_caches}


def _conditional_formulas(archive: ZipFile) -> dict:
    x = _SPREADSHEET
    result = {}
    for name in archive.namelist():
        if _WORKSHEET.fullmatch(name) is None:
            continue
        rules = []
        for group in _read_xml(archive, name).findall(x + "conditionalFormatting"):
            for rule in group.findall(x + "cfRule"):
                formulas = rule.findall(x + "formula")
                if formulas:
                    rules.append(
                        (
                            dict(group.attrib),
                            dict(rule.attrib),
                            tuple(_xml_snapshot(formula) for formula in formulas),
                        )
                    )
        if rules:
            result[name] = rules
    return result


def _cell_style_records(archive: ZipFile) -> tuple:
    if "xl/styles.xml" not in archive.namelist():
        return ()
    root = _read_xml(archive, "xl/styles.xml")
    path = f"{_SPREADSHEET}cellStyles/{_SPREADSHEET}cellStyle"
    return tuple(dict(style.attrib) for style in root.iterfind(path))


def _blocked_at(error: Exception) -> str:
    message = str(error)
    if part := _SAFE_PART.search(message):
        return part[1]
    if message == "검사할 텍스트가 파일당 한도를 초과했습니다.":
        return "inspection text limit"
    if message == "가명 사본에 이미 가린 원문이 남아 있습니다.":
        return "known original residue"
    if message == "파일의 개인정보 검사 시간이 초과되었습니다.":
        return "inspection time limit"
    if message == "편집기 메타데이터의 보호 값을 확인할 수 없습니다.":
        return "unsupported editor identity"
    reasons = []
    trace = error.__traceback__
    while trace is not None:
        frame = trace.tb_frame
        function = frame.f_code.co_name
        if function == "_parts" and "roots" not in frame.f_locals:
            member = getattr(frame.f_locals.get("part"), "filename", None)
            if member is None:
                reasons.append("ZIP structure or size limit")
            elif _SAFE_MEMBER.fullmatch(member):
                reasons.append(member)
            else:
                reasons.append("unsupported ZIP member")
        elif function == "_xml":
            from lxml import etree

            node = frame.f_locals.get("node")
            if node is not None:
                key = frame.f_locals.get("key")
                attribute = etree.QName(key).localname if key in node.attrib else None
                location = etree.QName(node).localname
                reasons.append(f"{location}@{attribute}" if attribute else location)
        elif function == "_inspect_formula":
            return (
                "unsupported formula syntax"
                if message == "지원하지 않거나 검사할 수 없는 파일 구성이 있습니다."
                else "protected content in formula"
            )
        elif function in {
            "_check_xlsx_optional_references",
            "_prepare_xlsx_optional_parts",
            "_calc_chain",
            "_xlsx_inactive_label_ids",
        }:
            reasons.append(function)
        trace = trace.tb_next
    return " / ".join(reasons) or "unclassified format rejection"


def _check_roundtrip(
    name: str,
    source: bytes,
    copy: bytes,
    restored: bytes,
    removed: tuple[str, ...],
    path_references: dict[str, str],
    office_references: dict,
) -> dict:
    with (
        ZipFile(io.BytesIO(source)) as original,
        ZipFile(io.BytesIO(copy)) as issued,
        ZipFile(io.BytesIO(restored)) as recovered,
    ):
        cell_counts = _check_cells(name, original, issued, recovered)
        conditions = _conditional_formulas(original)
        _require(
            conditions
            == _conditional_formulas(issued)
            == _conditional_formulas(recovered),
            name,
            "conditional formatting formulas and rule attributes",
        )
        cell_counts["conditional_formulas"] = sum(
            len(formulas) for rules in conditions.values() for _, _, formulas in rules
        )
        _require(
            _cell_style_records(original) == _cell_style_records(recovered),
            name,
            "restored cell style labels and references",
        )
        discarded = {name for name in removed if name in original.namelist()}
        original_binaries = [
            raw
            for part in discarded
            if part.startswith(("docProps/thumbnail.", "xl/printerSettings/"))
            if (raw := original.read(part))
        ]
    allowed_comment = b""
    if path_references:
        _require(
            len(path_references) == 1 and "xl/workbook.xml#absPath" in removed,
            name,
            "room path reference count",
        )
        allowed_comment = next(iter(path_references)).encode("ascii")
        _require(
            bool(_PATH_REFERENCE.fullmatch(allowed_comment)),
            name,
            "opaque path reference",
        )
    binary_views = [(raw, base64.b64encode(raw)) for raw in original_binaries]
    if office_references:
        _require(len(office_references) == 1, name, "Office scope reference count")
        reference = next(iter(office_references)).encode("ascii")
        _require(
            bool(_OFFICE_REFERENCE.fullmatch(reference)),
            name,
            "opaque Office scope reference",
        )
        allowed_comment = reference + b"\n" + allowed_comment
    for artifact, comment in ((copy, allowed_comment), (restored, b"")):
        with ZipFile(io.BytesIO(artifact)) as output:
            _require(
                discarded.isdisjoint(output.namelist()), name, "removed ZIP members"
            )
            _require(output.comment == comment, name, "ZIP archive comment")
            for info in output.infolist():
                _require(
                    not info.comment and not info.extra, name, "ZIP member metadata"
                )
                data = output.read(info)
                _require(
                    all(
                        raw not in data and encoded not in data
                        for raw, encoded in binary_views
                    ),
                    name,
                    "discarded binary residue",
                )
    return cell_counts


def _measure(
    scratch: Path, manifest: Path, corpus: Path, *, printer_policy: str
) -> dict:
    audit_stage = os.environ.get("POOKA_OFFICE_AUDIT_VEILKIT_STAGE")
    matcher = audit_matcher(Path(audit_stage) if audit_stage else None)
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

    if os.environ.get("POOKA_BUNDLED_VEILKIT") == "1":
        from pipeline.privacy import rules
        from veilkit import detect_pii

        rules.detect_pii = detect_pii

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
        entry = corpus / name
        data = entry.read_bytes()
        _require(_digest(data) == expected, name, "input SHA-256")
        vault = Vault()
        stage = "mask"
        started = time.perf_counter()
        try:
            copy, report = _operate(operations["mask"], data, vault, {})
            mask_seconds = time.perf_counter() - started
            if not copy:
                raise RuntimeError(f"{name} returned no bytes from mask.")
            stage = "verify"
            verified, _ = _operate(operations["verify"], copy, vault, {})
            _require(verified is None, name, "verify response")
            stage = "restore"
            recovered, recovery = _operate(operations["restore"], copy, vault, {})
            if not recovered:
                raise RuntimeError(f"{name} returned no bytes from restore.")
            cell_counts = _check_roundtrip(
                name,
                data,
                copy,
                recovered,
                report.removed_parts,
                getattr(vault, "excel_paths", {}),
                getattr(vault, "office_scopes", {}),
            )
            _require(
                recovery.unresolved == 0
                and 0
                <= report.changed - recovery.changed
                <= cell_counts["cleared_formula_caches"],
                name,
                "same-room token recovery with formula cache accounting",
            )
            results[name] = {
                "issued": True,
                "mask_seconds": mask_seconds,
                "removed_parts": report.removed_parts,
                "vault_literal_hits": literal_hits(
                    copy, (set(vault.entries.values()),), vault.entries
                ),
                **cell_counts,
            }
            if matcher is not None:
                results[name]["vault_logical_hits"] = logical_hits(
                    copy, set(vault.entries.values()), matcher
                )
                scopes = getattr(vault, "office_scopes", {})
                if scopes:
                    results[name]["scope_logical_hits"] = logical_hits(
                        copy, next(iter(scopes.values())).values, matcher
                    )
        except FileProtectionError as error:
            if stage != "mask":
                raise
            _require(
                not vault.entries and not getattr(vault, "excel_paths", {}),
                name,
                "empty vault after rejection",
            )
            results[name] = {
                "issued": False,
                "blocked_at": _blocked_at(error),
                "mask_seconds": time.perf_counter() - started,
            }
        _require(
            _digest(entry.read_bytes()) == expected, name, "post-run input SHA-256"
        )

    extra = corpus / _EXTRA_SAMPLE
    data = extra.read_bytes()
    _require(_digest(data) == _EXTRA_DIGEST, _EXTRA_SAMPLE, "input SHA-256")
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
        _require(recovery.unresolved == 0, _EXTRA_SAMPLE, "same-room token recovery")
        _check_roundtrip(
            _EXTRA_SAMPLE,
            data,
            copy,
            restored,
            report.removed_parts,
            getattr(vault, "excel_paths", {}),
            getattr(vault, "office_scopes", {}),
        )
        extra_result = {"issued": True}
    _require(
        _digest(extra.read_bytes()) == _EXTRA_DIGEST,
        _EXTRA_SAMPLE,
        "post-run input SHA-256",
    )
    return {"files": results, "empty_detector_probe": {_EXTRA_SAMPLE: extra_result}}


def _run_revision(
    repo: Path,
    ref: str,
    scope: Path,
    sandbox: str,
    ner: Path,
    printer_policy: str,
    corpus: Path,
    veilkit_stage: Path | None,
    *,
    office_qualification: bool = False,
    audit_stage: Path | None = None,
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
    if veilkit_stage is not None:
        env["PYTHONPATH"] += os.pathsep + str(veilkit_stage)
        env["POOKA_BUNDLED_VEILKIT"] = "1"
        if office_qualification:
            env["POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST"] = str(
                veilkit_stage / "veilkit-bundle.json"
            )
    if audit_stage is not None:
        env["POOKA_OFFICE_AUDIT_VEILKIT_STAGE"] = str(audit_stage)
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
            str(corpus),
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
                    scope,
                    scope.parent / "manifest.json",
                    Path(sys.argv[4]),
                    printer_policy=sys.argv[3],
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
    parser.add_argument("--candidate-veilkit-stage", type=Path)
    parser.add_argument("--release-veilkit-stage", type=Path)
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
    text = _git(args.repo, "show", _CORPUS_MANIFEST_BLOB)
    hashes = dict(
        re.findall(r"\| `tests/test_files/([\w.-]+\.xlsx)` \| `([0-9a-f]{64})`", text)
    )
    if len(hashes) != 32:
        parser.error("expected 32 SHA-256-pinned XLSX files")

    with tempfile.TemporaryDirectory(prefix="pooka-xlsx-measure-") as workspace:
        root = Path(workspace).resolve()
        (root / "manifest.json").write_text(json.dumps(hashes))
        corpus = args.corpus.resolve(strict=True)
        for name, expected in {**hashes, _EXTRA_SAMPLE: _EXTRA_DIGEST}.items():
            data = (args.corpus / name).read_bytes()
            if _digest(data) != expected:
                parser.error(f"Input SHA-256 mismatch for {name}.")
        audit_stage = (
            args.candidate_veilkit_stage.resolve(strict=True)
            if args.candidate_veilkit_stage
            else None
        )
        before_sha, before = _run_revision(
            args.repo,
            args.baseline,
            root / "baseline",
            sandbox,
            ner,
            args.printer_policy,
            corpus,
            args.release_veilkit_stage.resolve(strict=True)
            if args.release_veilkit_stage
            else None,
            audit_stage=audit_stage,
        )
        after_sha, after = _run_revision(
            args.repo,
            args.candidate,
            root / "candidate",
            sandbox,
            ner,
            args.printer_policy,
            corpus,
            args.candidate_veilkit_stage.resolve(strict=True)
            if args.candidate_veilkit_stage
            else None,
            office_qualification=args.candidate_veilkit_stage is not None,
            audit_stage=audit_stage,
        )
        for name, expected in {**hashes, _EXTRA_SAMPLE: _EXTRA_DIGEST}.items():
            _require(
                _digest((args.corpus / name).read_bytes()) == expected,
                name,
                "post-run source SHA-256",
            )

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
