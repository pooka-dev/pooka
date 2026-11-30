"""Search local Office evidence for operator markers without reporting their values."""

import argparse
import json
import os
import runpy
import stat
import unicodedata
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

EVIDENCE = runpy.run_path(str(Path(__file__).with_name("acceptance-evidence.py")))
ZIP_ERRORS = (OSError, ValueError, KeyError, BadZipFile, ElementTree.ParseError)
MAX_BYTES = 128 * 1024**2


def variants(text):
    forward = text.replace("\\", "/")
    return {
        text,
        forward,
        forward.replace("/", "\\"),
        quote(forward, safe="/:"),
        json.dumps(text, ensure_ascii=True)[1:-1],
    }


def fold(value):
    return unicodedata.normalize("NFC", value).casefold()


def scan(root, markers, *, normalize=fold, expand=True):
    initials = {
        key: normalize(value.split(":", 1)[1].strip())
        for key, value in markers.items()
        if expand and value.startswith("initials:") and value.split(":", 1)[1].strip()
    }
    keyed_values = {
        key: sorted(variants(value) if expand else {value})
        for key, value in markers.items()
        if key not in initials
    }
    encoded = {
        key: tuple(
            raw.encode(encoding)
            for value in values
            for raw in {value, normalize(value)}
            for encoding in EVIDENCE["TEXT_ENCODINGS"]
            if raw
        )
        for key, values in keyed_values.items()
    }
    issues = []
    matches = []
    count = 0

    def record(path):
        nonlocal count
        relative = path.relative_to(root).as_posix() if root.is_dir() else path.name
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                return
            if info.st_size > MAX_BYTES:
                issues.append({"file": relative, "reason": "file exceeds audit limit"})
                return
            data = path.read_bytes()
            count += 1
            decoded = [
                normalize(data.decode(encoding, errors="replace"))
                for encoding in EVIDENCE["TEXT_ENCODINGS"]
            ]
            office = path.suffix.lower() in EVIDENCE["PACKAGE_PARTS"]
            if office:
                with ZipFile(path) as archive:
                    if (
                        sum(member.file_size for member in archive.infolist())
                        > MAX_BYTES
                    ):
                        raise ValueError("archive exceeds audit limit")
                    if initials:
                        for name in archive.namelist():
                            if not name.endswith((".xml", ".rels", ".hpf")):
                                continue
                            xml = ElementTree.fromstring(archive.read(name))
                            values = {
                                normalize(value)
                                for node in xml.iter()
                                for attribute, value in node.attrib.items()
                                if attribute.rsplit("}", 1)[-1].casefold() == "initials"
                            }
                            for key, value in initials.items():
                                if value in values:
                                    matches.append(
                                        {
                                            "file": relative,
                                            "marker": key,
                                            "parts": [name],
                                        }
                                    )
            for key, values in keyed_values.items():
                parts = set()
                if (
                    any(item in data for item in encoded[key])
                    or any(
                        normalize(value) in text for value in values for text in decoded
                    )
                    or any(normalize(value) in normalize(relative) for value in values)
                ):
                    parts.add("file bytes or path")
                if office:
                    for value in values:
                        parts.update(
                            EVIDENCE["marker_locations"](
                                path, value, None, normalize=normalize
                            )
                        )
                if parts:
                    matches.append(
                        {"file": relative, "marker": key, "parts": sorted(parts)}
                    )
        except ZIP_ERRORS:
            issues.append(
                {"file": relative, "reason": "cannot inspect file or Office package"}
            )

    if root.is_dir():

        def walk_error(error):
            issues.append({"reason": "cannot read a directory", "errno": error.errno})

        for directory, _, files in os.walk(root, onerror=walk_error):
            for name in sorted(files):
                record(Path(directory) / name)
    else:
        record(root)
    return {"filesScanned": count, "matches": matches, "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markers-file", type=Path, required=True)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    marker_file = args.markers_file.resolve(strict=True)
    markers = marker_file_values(marker_file)
    results = []
    for path in args.paths:
        root = path.resolve(strict=True)
        if root == marker_file or root in marker_file.parents:
            parser.error("keep the marker file outside the audited paths")
        results.append(public_result(scan(root, markers)))
    print(json.dumps({"targets": results}, ensure_ascii=False, indent=2))
    return int(any(item["matches"] or item["issues"] for item in results))


def marker_file_values(marker_file):
    lines = {
        number: value.strip()
        for number, value in enumerate(
            marker_file.read_text(encoding="utf-8-sig").splitlines(), 1
        )
        if value.strip()
    }
    if not lines:
        raise ValueError(
            "provide one nonempty real name, initial, account or path per line"
        )
    return lines


def public_result(finding):
    # User filenames and archive member names can also be sensitive.
    return {
        "filesScanned": finding["filesScanned"],
        "matches": [{"markerLine": match["marker"]} for match in finding["matches"]],
        "issues": [{"reason": issue["reason"]} for issue in finding["issues"]],
    }


if __name__ == "__main__":
    raise SystemExit(main())
