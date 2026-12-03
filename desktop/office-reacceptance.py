"""Run 002 Office cases against an installed pooka and write result.json."""

import argparse
import html
import json
import os
import platform
import plistlib
import re
import runpy
import subprocess
import tempfile
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / "test-fixtures" / "office-reacceptance"
EVIDENCE = runpy.run_path(str(HERE / "acceptance-evidence.py"))
AUDIT = runpy.run_path(str(HERE / "office-evidence-audit.py"))
RESAVE = runpy.run_path(str(HERE / "office-resave-evidence.py"))
RUNTIME = runpy.run_path(str(HERE / "office-runtime-evidence.py"))
REJECTED = "FILE_PROTECTION_REJECTED"
INSPECTION_ERRORS = (
    BadZipFile,
    ElementTree.ParseError,
    KeyError,
    OSError,
    SyntaxError,
    ValueError,
    subprocess.SubprocessError,
)
IGNORED = {"\u034f", "\u3164", "\uffa0"}


def comparable(text):
    return unicodedata.normalize(
        "NFC",
        "".join(
            c for c in text if c not in IGNORED and unicodedata.category(c) != "Cf"
        ),
    )


def marker_locations(path, value, *, variants=False):
    return EVIDENCE["marker_locations"](
        path, value, None, normalize=comparable if variants else None
    )


def package_parts(path):
    with ZipFile(path) as archive:
        members = [member for member in archive.infolist() if not member.is_dir()]
        names = sorted(member.filename for member in members)
        if (
            len(names) != len(set(names))
            or sum(member.file_size for member in members) > 32 * 1024**2
        ):
            raise ValueError(f"{path.name}: duplicate names or excessive expanded size")
        if EVIDENCE["PACKAGE_PARTS"][path.suffix.lower()] not in names:
            raise ValueError(f"{path.name}: missing Office document part")
        return names


def missing_anchors(path, anchors):
    missing = []
    with ZipFile(path) as archive:
        parsed = {}
        for anchor in anchors:
            part = anchor["part"]
            if part not in archive.namelist():
                found = False
            elif anchor["text"] is not None:
                raw = archive.read(part)
                found = any(
                    anchor["text"]
                    in html.unescape(raw.decode(encoding, errors="replace"))
                    for encoding in EVIDENCE["TEXT_ENCODINGS"]
                )
            elif anchor["xpath"] is None:
                found = True
            else:
                if part not in parsed:
                    parsed[part] = ElementTree.fromstring(archive.read(part))
                node = parsed[part].find(anchor["xpath"])
                value = node.text if node is not None else None
                found = (
                    node is not None
                    and (anchor["value"] is None or value == anchor["value"])
                    and (
                        anchor["prefix"] is None
                        or (value or "").startswith(anchor["prefix"])
                    )
                )
            if not found:
                missing.append(anchor["label"])
    return missing


def without_removed(source, removed, target):
    """Write the input as a copy and its restore keep it, and return the removals found in it."""
    applied = []
    edited = {}
    with ZipFile(source) as archive:
        names = set(archive.namelist())
        for item in removed:
            if item["part"] not in names:
                continue
            if item["xpath"] is None:
                applied.append(item)
                continue
            if item["part"] not in edited:
                edited[item["part"]] = ElementTree.fromstring(archive.read(item["part"]))
            root = edited[item["part"]]
            parents = {child: parent for parent in root.iter() for child in parent}
            nodes = root.findall(item["xpath"])
            for node in nodes:
                parents[node].remove(node)
            if nodes:
                applied.append(item)
        dropped = {item["part"] for item in applied if item["xpath"] is None}
        with ZipFile(target, "w") as result:
            result.comment = archive.comment
            for member in archive.infolist():
                if member.is_dir() or member.filename in dropped:
                    continue
                result.writestr(
                    member,
                    ElementTree.tostring(edited[member.filename], encoding="utf-8")
                    if member.filename in edited
                    else archive.read(member),
                )
    return applied


def remaining_removals(path, applied):
    with ZipFile(path) as archive:
        names = set(archive.namelist())
        return sorted(
            item["reported"] or f"{item['part']} {item['xpath']}"
            for item in applied
            if item["part"] in names
            and (
                item["xpath"] is None
                or ElementTree.fromstring(archive.read(item["part"])).find(
                    item["xpath"]
                )
                is not None
            )
        )


def preflight(row, sample, path, resaved, policy=None):
    row["inputSha256"] = EVIDENCE["sha256"](path)
    if not resaved and row["inputSha256"] != sample["sha256"]:
        raise ValueError("Input SHA-256 differs from the checked-in fixture")
    row["inputParts"] = package_parts(path)
    if resaved:
        policy = policy or RESAVE["package_policy"]()
        row.update(RESAVE["native_package"](path, policy))
        if sample["nativeExpected"] == "block":
            intentional = RESAVE["native_package"](FIXTURES / sample["file"], policy)
            row["unexpectedParts"] = [
                item
                for item in row["unexpectedParts"]
                if item not in intentional["unexpectedParts"]
            ]
            row["unexpectedXmlConstructs"] = [
                item
                for item in row["unexpectedXmlConstructs"]
                if item not in intentional["unexpectedXmlConstructs"]
            ]
    if row.get("nativeLimitationsInInput"):
        row["nativeExpectedWithDefaultParts"] = (
            "editor-limitation if matching rejection"
        )
    anchors = []
    row["nativeSyntaxAnchorsToReview"] = []
    for anchor in sample["anchors"]:
        if resaved and anchor["text"] is not None and not anchor.get("public"):
            row["nativeSyntaxAnchorsToReview"].append(
                {"part": anchor["part"], "text": anchor["text"]}
            )
        else:
            anchors.append(anchor)
    missing = missing_anchors(path, anchors)
    if missing:
        raise ValueError(f"Input structure missing: {missing}")
    if not resaved:
        with tempfile.TemporaryDirectory() as folder:
            applied = without_removed(
                path, sample.get("removed", []), Path(folder) / path.name
            )
        if len(applied) != len(sample.get("removed", [])):
            raise ValueError("Input lacks a part or node the fixture expects removed")
    row["markers"] = []
    for marker in sample["markers"]:
        observed = marker_locations(path, marker["text"])
        row["markers"].append({"label": marker["label"], "inputParts": observed})
        required = set(marker["parts"]) if not resaved else set()
        if not observed or not required.issubset(observed):
            raise ValueError(
                f"Input marker lost or moved out of its expected ZIP part: {marker['label']}"
            )
    return anchors


def assess(row, sample, anchors, output, source=None):
    result = row["operations"]
    mask = result.get("mask", {})
    is_block = (
        mask.get("status") == 400
        and mask.get("code") == REJECTED
        and not mask.get("hasData", True)
    )
    is_copy = mask.get("status") == 200 and mask.get("hasData")
    row["observed"] = (
        "block"
        if is_block
        else ("mask" if mask.get("changed") else "pass")
        if is_copy
        else "error"
    )
    if result.get("error"):
        row["issues"].append(result["error"])
    expected = row.get("expected", sample["expected"])
    if is_block:
        limitations = [
            entry
            for entry in row.get("nativeLimitationsInInput", [])
            if entry["detail"] == mask.get("detail")
        ]
        if len(row.get("nativeLimitationsInInput", [])) == len(
            limitations
        ) == 1 and not (
            row.get("unexpectedParts")
            or row.get("unexpectedXmlConstructs")
            or row["issues"]
        ):
            row["editorLimitations"] = limitations
            row["caseVerdict"] = "editor-limitation"
            return
        if row.get("nativeLimitationsInInput"):
            row["issues"].append(
                "Cannot attribute rejection to exactly one known editor part"
            )
        if row.get("unexpectedParts") or row.get("unexpectedXmlConstructs"):
            row["issues"].append(
                "Rejected input contains other unsupported parts or constructs"
            )
        if expected == "block" and mask.get("detail") != sample.get("blockDetail"):
            row["issues"].append("Block detail differs from the fixture expectation")
    if expected == "observe":
        if not is_copy and not is_block:
            row["issues"].append(
                "Observation produced no valid copy or product rejection"
            )
        row["caseVerdict"] = "observation"
    elif (
        is_copy and expected in {"pass", "mask"} and row.get("nativeLimitationsInInput")
    ):
        row["caseVerdict"] = "editor-compatibility-observation"
    elif row["observed"] != expected and not (expected == "pass" and is_copy):
        row["issues"].append(f"Expected {expected}, observed {row['observed']}")
    if not is_copy or expected == "block":
        return
    expected_spans = sum(marker["occurrences"] for marker in sample["markers"])
    row["expectedMarkerOccurrences"] = expected_spans
    if mask["changed"] > expected_spans:
        row["overMask"].append(
            f"Changed {mask['changed']} spans for {expected_spans} source markers"
        )
    with tempfile.TemporaryDirectory() as folder:
        # Copies drop the specified parts and nodes, and restores keep them dropped.
        reference = Path(folder) / source.name
        applied = without_removed(source, sample.get("removed", []), reference)
        check_copies(row, sample, anchors, output, reference, applied)


def check_copies(row, sample, anchors, output, reference, applied):
    result = row["operations"]
    mask = result["mask"]
    row["removedParts"] = sorted(mask.get("removedParts") or [])
    if row["removedParts"] != sorted(
        item["reported"] for item in applied if item["reported"]
    ):
        row["issues"].append("Removed parts differ from the fixture expectation")
    reference_parts = package_parts(reference)
    dropped = missing_anchors(reference, anchors)
    anchors = [item for item in anchors if item["label"] not in dropped]
    row["residualMarkerCount"] = None
    for operation in ("mask", "restore"):
        step = result.get(operation, {})
        if not step.get("artifact"):
            row["issues"].append(f"Missing {operation} artifact")
            continue
        path = output / step["artifact"]
        if package_parts(path) != reference_parts:
            row["issues"].append(f"ZIP part set changed during {operation}")
        remaining = remaining_removals(path, applied)
        if remaining:
            row["issues"].append(
                f"Removed structure remains after {operation}: {remaining}"
            )
        strict_anchors = (
            anchors
            if operation == "restore"
            else [item for item in anchors if not item.get("public")]
        )
        missing = missing_anchors(path, strict_anchors)
        if missing:
            row["issues"].append(f"Structure lost during {operation}: {missing}")
        if operation == "mask":
            removed_public = missing_anchors(
                path, [item for item in anchors if item.get("public")]
            )
            if removed_public:
                row["overMask"].extend(
                    f"Public value removed: {label}" for label in removed_public
                )
            for observed, marker in zip(row["markers"], sample["markers"], strict=True):
                observed["maskedParts"] = marker_locations(
                    path, marker["text"], variants=True
                )
                observed["partialResidualParts"] = {
                    str(index): hits
                    for index, fragment in enumerate(marker["fragments"], 1)
                    if (hits := marker_locations(path, fragment, variants=True))
                }
            row["residualMarkerCount"] = sum(
                bool(m["maskedParts"]) for m in row["markers"]
            )
            row["partialResidualCount"] = sum(
                len(m["partialResidualParts"]) for m in row["markers"]
            )
            if row["residualMarkerCount"] or row["partialResidualCount"]:
                finding = "Original or partial marker remains in the masked archive"
                row["issues"].append(finding)
        else:
            row["restoredLogicalDifferences"] = RESAVE["changed_text_parts"](
                reference, path
            )
            if row["restoredLogicalDifferences"]:
                row["issues"].append(
                    "Restored logical text or attributes differ from the input"
                )
            for observed, marker in zip(row["markers"], sample["markers"], strict=True):
                restored = marker_locations(path, marker["text"])
                observed["restoredParts"] = restored
                if set(restored) != set(marker_locations(reference, marker["text"])):
                    row["issues"].append(
                        f"Marker did not round trip in the same parts: {marker['label']}"
                    )
    if result.get("verify", {}).get("status") != 200:
        row["issues"].append("Copy verification failed or did not run")
    if result.get("restore", {}).get("changed") != mask["changed"]:
        row["issues"].append("Restore changed count differs from mask")


def ner_proofs(rows):
    return [
        {"file": row["file"], "marker": marker["label"]}
        for row, sample, _, _ in rows
        if row.get("observed") == "mask"
        and row.get("operations", {}).get("verify", {}).get("status") == 200
        and row.get("operations", {}).get("restore", {}).get("status") == 200
        for marker, evidence in zip(sample["markers"], row.get("markers", []))
        if marker["nerOnly"]
        and evidence.get("inputParts")
        and set(evidence["inputParts"]) == set(evidence.get("restoredParts", []))
        and evidence.get("maskedParts") == []
        and evidence.get("partialResidualParts") == {}
    ]


def bundle_runtime(executable):
    root = executable.parent / "resources"
    if platform.system() == "Darwin":
        root = executable.parents[1] / "Resources"
    return root / "runtime"


def bundle_identity(executable):
    runtime = bundle_runtime(executable)
    identity = {
        name: json.loads((runtime / file).read_bytes())
        for name, file in (
            ("release", "desktop-release.json"),
            ("veilkit", "veilkit-bundle.json"),
            ("ner", "korean-ner/manifest.json"),
        )
    }
    identity["nerManifestSha256"] = EVIDENCE["sha256"](
        runtime / "korean-ner/manifest.json"
    )
    identity["releaseManifestSha256"] = EVIDENCE["sha256"](
        runtime / "desktop-release.json"
    )
    identity["onnxruntimeTestFiles"] = [
        str(path.relative_to(runtime))
        for path in (runtime / "python").rglob("onnxruntime_test*")
    ]
    return identity


def installed_from(record, report):
    claim = json.loads(record.read_bytes())
    expected = {
        "installerSha256": report["installer"]["sha256"],
        "executableSha256": report["executableSha256"],
        "releaseManifestSha256": report["bundle"]["releaseManifestSha256"],
        "sourceCommit": report["bundle"]["release"]["source_commit"],
    }
    if any(claim.get(key) != value for key, value in expected.items()) or not claim.get(
        "method"
    ):
        raise ValueError(
            "The operator installation record does not match this installer and installation"
        )
    if Path(claim["installedPath"]).resolve(strict=True) != Path(report["executable"]):
        raise ValueError(
            "Installed executable path differs from the installation record"
        )
    linkage = {
        "operatorRecordSha256": EVIDENCE["sha256"](record),
        "method": claim["method"],
    }
    installer = Path(report["installer"]["file"]).resolve(strict=True)
    if platform.system() == "Darwin":
        mounted = Path(claim["mountedExecutable"]).resolve(strict=True)
        inventory = subprocess.run(
            ["/usr/bin/hdiutil", "info", "-plist"],
            capture_output=True,
            check=True,
            timeout=20,
        )
        images = plistlib.loads(inventory.stdout)["images"]
        roots = [
            Path(entity["mount-point"]).resolve()
            for image in images
            if image.get("image-path")
            and Path(image["image-path"]).resolve() == installer
            for entity in image.get("system-entities", [])
            if entity.get("mount-point")
        ]
        if not any(root in mounted.parents for root in roots):
            raise ValueError("Mounted executable is outside the supplied DMG")
        if (
            EVIDENCE["sha256"](mounted) != expected["executableSha256"]
            or EVIDENCE["sha256"](bundle_runtime(mounted) / "desktop-release.json")
            != expected["releaseManifestSha256"]
        ):
            raise ValueError("Mounted DMG payload differs from the installed app")
        linkage["verifiedAgainstMountedDmg"] = True
    elif platform.system() == "Windows":
        log_hash = EVIDENCE["sha256"](Path(claim["installTranscript"]))
        if log_hash != claim["installTranscriptSha256"]:
            raise ValueError("NSIS installation transcript SHA-256 differs")
        linkage["operatorInstallTranscriptSha256"] = log_hash
    return linkage


def storage_entries(home):
    def raise_scan_error(error):
        raise error

    return sorted(
        str((Path(directory) / name).relative_to(home))
        for directory, dirs, files in os.walk(home, onerror=raise_scan_error)
        for name in dirs + files
        if name.casefold() == ".onnxruntime"
    )


def run_application(args, output, pending, report):
    with tempfile.TemporaryDirectory(prefix="pooka-office-home-") as scratch:
        home = Path(scratch)
        before = storage_entries(home)
        report["network"] = {
            "policy": "seatbelt-ipv4-loopback-tcp"
            if args.seatbelt_loopback
            else "operator-network",
            "before": RUNTIME["network_snapshot"](output, "before"),
        }
        launch = {
            "executable": str(args.executable),
            "home": scratch,
            "output": str(output),
            "injectOrt": not args.no_env_inject,
            "sidecar": args.seatbelt_loopback,
            "sidecarOrtEnv": args.sidecar_ort_env,
            "cases": [
                {
                    "file": row["file"],
                    "path": str(path),
                    "expected": row["expected"],
                    "inputSha256": row["inputSha256"],
                }
                for row, _, path, _ in pending
            ],
        }
        result = {}
        error = None
        try:
            env = {
                key: value
                for key, value in os.environ.items()
                if key.upper() not in {"ORT_DISABLE_TELEMETRY", "NODE_OPTIONS"}
            }
            env.update(HOME=scratch, CFFIXED_USER_HOME=scratch)
            process = subprocess.run(
                RUNTIME["app_command"](
                    args.node,
                    HERE / "office-reacceptance.cjs",
                    output,
                    args.seatbelt_loopback,
                ),
                input=json.dumps(launch),
                capture_output=True,
                encoding="utf-8",
                env=env,
                timeout=210 + 110 * len(pending),
                check=False,
            )
            if process.returncode != 0:
                error = process.stderr.strip() or f"Node exited {process.returncode}"
            else:
                result = json.loads(process.stdout)
                if result.get("error") and process.stderr:
                    (output / "application-debug.txt").write_text(
                        process.stderr, encoding="utf-8"
                    )
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            error = str(exc)
        finally:
            new = sorted(set(storage_entries(home)) - set(before))
            cases = result.pop("cases", {})
            report["application"] = result
            if error:
                report["application"]["error"] = error
            report["ortStorage"] = {
                "mode": "not-injected" if args.no_env_inject else "injected",
                "newCount": len(new),
                "paths": new,
                **RUNTIME["storage_contents"](home, new),
            }
            if args.sidecar_ort_env is not None:
                report["ortStorage"]["mode"] = "python-guard"
                expected = (
                    {"present": False, "value": None}
                    if args.sidecar_ort_env == "unset"
                    else {"present": True, "value": "0"}
                )
                actual = result.get("runtime", {}).get("ortDisablePassedToSidecar")
                if actual != expected and not report["application"].get("error"):
                    report["application"]["error"] = (
                        "Sidecar ORT environment differs from the Python guard test condition"
                    )
            report["network"]["after"] = RUNTIME["network_snapshot"](output, "after")
            markers = {
                marker["label"] + " (" + sample["file"] + ")": marker["text"]
                for _, sample, _, _ in pending
                for marker in sample["markers"]
            }
            report["homeMarkerScan"] = AUDIT["scan"](
                home, markers, normalize=comparable, expand=False
            )
    return cases


def operator_audit(marker_file, inputs, output):
    private = marker_file.resolve(strict=True)
    targets = [output, *inputs]
    if any(
        target.resolve() == private or target.resolve() in private.parents
        for target in targets
    ):
        raise ValueError(
            "Keep the private marker list outside acceptance inputs and evidence"
        )
    markers = AUDIT["marker_file_values"](private)
    reports = [AUDIT["public_result"](AUDIT["scan"](item, markers)) for item in targets]
    return {
        "filesScanned": sum(item["filesScanned"] for item in reports),
        "matches": [entry for item in reports for entry in item["matches"]],
        "issues": [entry for item in reports for entry in item["issues"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True, type=Path)
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="New directory for JSON and Office evidence",
    )
    parser.add_argument(
        "--installer",
        type=Path,
        help="DMG or NSIS EXE whose installed executable is being tested",
    )
    parser.add_argument(
        "--source-commit", help="Expected complete Git commit for installed metadata"
    )
    parser.add_argument(
        "--installed-from",
        type=Path,
        help="Operator record connecting the installer to its executable",
    )
    parser.add_argument(
        "--audit-markers-file",
        type=Path,
        help="Private operator identity and path markers",
    )
    parser.add_argument(
        "--no-env-inject",
        action="store_true",
        help="Skip harness injection while reproducing any packaged launcher override",
    )
    parser.add_argument(
        "--seatbelt-loopback",
        action="store_true",
        help="macOS: run the bundled sidecar under Seatbelt with IPv4 loopback TCP only",
    )
    parser.add_argument(
        "--sidecar-ort-env",
        choices=("unset", "0"),
        help="macOS: override the launcher ORT setting to exercise the Python guard alone",
    )
    parser.add_argument("--inputs", type=Path, default=FIXTURES)
    parser.add_argument(
        "--resaved",
        action="store_true",
        help="Use explicitly selected native editor re-saves",
    )
    parser.add_argument(
        "--case",
        action="append",
        help="Fixture basename. Repeat to select several cases",
    )
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    args.executable = args.executable.resolve(strict=True)
    if bool(args.installer) != bool(args.installed_from):
        parser.error("--installer and --installed-from must be supplied together")
    if args.installer and not args.audit_markers_file:
        parser.error("--installer requires --audit-markers-file")
    if args.seatbelt_loopback and platform.system() != "Darwin":
        parser.error("--seatbelt-loopback requires macOS")
    if args.sidecar_ort_env is not None:
        if platform.system() != "Darwin":
            parser.error("--sidecar-ort-env requires macOS")
        args.no_env_inject = True
    if args.no_env_inject and platform.system() == "Darwin":
        args.seatbelt_loopback = True
    if args.resaved and (not args.case or args.inputs.resolve() == FIXTURES):
        parser.error(
            "--resaved needs a separate --inputs directory and explicit --case selections"
        )
    if args.source_commit and not re.fullmatch("[a-f0-9]{40}", args.source_commit):
        parser.error("--source-commit must be a full lowercase Git SHA-1")
    manifest = json.loads((FIXTURES / "manifest.json").read_bytes())
    known = {item["file"]: item for item in manifest["samples"]}
    if args.case and (
        set(args.case) - known.keys() or len(set(args.case)) != len(args.case)
    ):
        parser.error("--case must be a unique basename from the checked-in manifest")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "executable": str(args.executable),
        "mode": "native-resave" if args.resaved else "generated",
        "fixtureManifestSha256": EVIDENCE["sha256"](FIXTURES / "manifest.json"),
        "cases": [],
    }
    pending = []
    inputs = []
    try:
        report["executableSha256"] = EVIDENCE["sha256"](args.executable)
        if args.installer:
            report["installer"] = {
                "file": str(args.installer),
                "sha256": EVIDENCE["sha256"](args.installer),
            }
        report["bundle"] = bundle_identity(args.executable)
        if args.installed_from:
            report["installer"]["linkage"] = installed_from(args.installed_from, report)
        installed_commit = report["bundle"]["release"]["source_commit"]
        if args.source_commit and installed_commit != args.source_commit:
            raise ValueError(
                f"Expected bundled source {args.source_commit}, got {installed_commit}"
            )
        policy = (
            RESAVE["package_policy"](
                bundle_runtime(args.executable)
                / "backend/pipeline/file_pseudonyms/formats.py"
            )
            if args.resaved
            else None
        )
        for name in args.case or known:
            sample = known[name]
            path = (args.inputs / name).absolute()
            inputs.append(path)
            row = {
                "file": name,
                "expected": sample["nativeExpected"]
                if args.resaved
                else sample["expected"],
                "issues": [],
                "overMask": [],
                "observed": "not-run",
            }
            report["cases"].append(row)
            try:
                anchors = preflight(row, sample, path, args.resaved, policy)
                pending.append((row, sample, path, anchors))
            except INSPECTION_ERRORS as exc:
                row["issues"].append(str(exc))
        results = run_application(args, output, pending, report) if pending else {}
        runtime = report.get("application", {}).get("runtime")
        if runtime and runtime["version"] != report["bundle"]["release"]["app_version"]:
            report["error"] = "Launched app version differs from its release manifest"
        for row, sample, path, anchors in pending:
            row["operations"] = results.get(row["file"], {})
            try:
                assess(row, sample, anchors, output, path)
            except INSPECTION_ERRORS as exc:
                row["issues"].append(str(exc))
            finally:
                row["finalInputSha256"] = (
                    EVIDENCE["sha256"](path) if path.is_file() else None
                )
                if row["finalInputSha256"] != row["inputSha256"]:
                    row["issues"].append("Input changed during acceptance")
    except INSPECTION_ERRORS as exc:
        report["error"] = str(exc)
    finally:
        telemetry = report.get("ortStorage", {})
        application = report.get("application", {})
        if telemetry:
            telemetry["nerProofs"] = ner_proofs(pending)
            telemetry["detectorExercised"] = bool(telemetry["nerProofs"])
            telemetry["valid"] = bool(
                application.get("closed") and telemetry["detectorExercised"]
            )
        for row in report["cases"]:
            row["caseVerdict"] = (
                "failed"
                if row["issues"]
                else row.get(
                    "caseVerdict", "over-mask" if row["overMask"] else "passed"
                )
            )
        result = output / "result.json"
        if args.audit_markers_file:
            result.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            try:
                report["operatorAudit"] = operator_audit(
                    args.audit_markers_file, inputs, output
                )
            except INSPECTION_ERRORS:
                report["operatorAudit"] = {
                    "issues": [
                        {"reason": "Operator evidence audit could not be completed"}
                    ]
                }
        network_issue = RUNTIME["network_gate"](report.get("network"))
        report["gateIssues"] = [
            issue
            for condition, issue in (
                (
                    report.get("error")
                    or application.get("error")
                    or application.get("closeError"),
                    "Application or evidence error",
                ),
                (
                    telemetry.get("newCount", 0) > 0,
                    "ONNX Runtime created a telemetry store",
                ),
                (
                    report.get("bundle", {}).get("onnxruntimeTestFiles"),
                    "ONNX Runtime test tooling is bundled",
                ),
                (
                    any(row["issues"] for row in report["cases"]),
                    "A case failed its expected checks",
                ),
                (
                    report.get("homeMarkerScan", {}).get("matches")
                    or report.get("homeMarkerScan", {}).get("issues"),
                    "Temporary HOME marker audit found residuals or was incomplete",
                ),
                (
                    report.get("operatorAudit", {}).get("matches")
                    or report.get("operatorAudit", {}).get("issues"),
                    "Operator evidence audit found residuals or was incomplete",
                ),
                (network_issue, network_issue),
            )
            if condition
        ]
        report["status"] = (
            "failed"
            if report["gateIssues"]
            else "passed"
            if telemetry.get("valid")
            and any(
                row["caseVerdict"] in {"passed", "over-mask"} for row in report["cases"]
            )
            else "incomplete"
        )
        report["passed"] = report["status"] == "passed"
        result.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(result)
    return {"passed": 0, "failed": 1, "incomplete": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
