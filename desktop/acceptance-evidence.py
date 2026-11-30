"""Collect local, reproducible checks for desktop installer acceptance."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import zlib
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, is_zipfile

ROOT = Path(__file__).resolve().parents[1]
BODY = "acceptance-body@example.test"
DOCX_AUTHOR = "acceptance-docx-author@example.test"
HWPX_AUTHOR = "acceptance-hwpx-author@example.test"
XLSX_NOTE = "acceptance-xlsx-note@example.test"
PACKAGE_PARTS = {
    ".docx": "word/document.xml",
    ".hwpx": "Contents/content.hpf",
    ".xlsx": "xl/workbook.xml",
}
TEXT_ENCODINGS = ("utf-8", "utf-16-le", "utf-16-be")
OFFICE_TEXT_RUNS = {"t", "delText"}
MAX_NESTED_ARCHIVES = 2
MAX_ARCHIVE_BYTES = 16 * 1024**2
MAX_EXPANDED_BYTES = 64 * 1024**2
MAX_ARCHIVE_MEMBERS = 4096


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def installed_identity(manifest, ref, tag):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    if tag is not None and not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("Expected a stable tag such as v1.2.3")
    source_ref = f"refs/tags/{tag}" if tag else ref
    commit = git("rev-parse", "--verify", "--end-of-options", source_ref + "^{commit}")
    package = json.loads(git("show", f"{commit}:desktop/package.json"))
    lock = json.loads(git("show", f"{commit}:desktop/veilkit-lock.json"))
    if tag and package["version"] != tag[1:]:
        raise ValueError(f"{tag}: tagged desktop/package.json has version {package['version']!r}")
    expected = {
        "app_version": package["version"],
        "source_commit": commit,
        "veilkit_version": lock["version"],
    }
    actual = json.loads(manifest.read_bytes())
    if not isinstance(actual, dict):
        raise ValueError(f"{manifest}: expected a JSON object")
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"{manifest}: {key} expected {value!r}, found {actual.get(key)!r}")
    return {"ref": source_ref, "manifest": str(manifest), **expected}


def edited_workbook(file, officecli):
    officecli = officecli.resolve(strict=True)
    expected = {
        "A4": ("text", "가상거래처-수정"),
        "B4": ("text", "15000"),
        "C4": ("formula", "B4*1.1"),
    }
    cells = {}
    for cell, (field, value) in expected.items():
        result = subprocess.check_output([officecli, "get", file, f"/Sheet1/{cell}", "--json"])
        (entry,) = json.loads(result)["data"]["results"]
        observed = {"text": entry["text"], **entry["format"]}
        cells[cell] = observed
        if observed.get(field) != value or (cell == "B4" and observed.get("type") != "Number"):
            raise ValueError(f"Sheet1!{cell}: expected {field}={value!r}, found {observed}")
    return {"file": str(file), "Sheet1": cells}


def marker_locations(path, marker, part, *, normalize=None):
    values = {marker, normalize(marker)} if normalize else {marker}
    encoded = [
        value.encode(encoding)
        for value in values
        if value
        for encoding in TEXT_ENCODINGS
    ]

    def contains(data):
        return any(value in data for value in encoded)

    def text_contains(text):
        if normalize is None:
            return marker in text
        normalized = normalize(text)
        return any(value in normalized for value in values if value)

    suffix = path.suffix.lower()
    if suffix in {".txt", ".md", ".csv"} and part is None:
        data = path.read_bytes()
        if not data:
            raise ValueError(f"{path}: expected a nonempty file")
        return [path.name] if contains(data) else []
    if suffix not in PACKAGE_PARTS:
        raise ValueError(
            "Expected a DOCX, HWPX or XLSX archive, or a TXT, MD or CSV file"
        )

    def member_contains(member, data):
        if (
            contains(data)
            or contains(member.extra)
            or contains(member.comment)
            or text_contains(member.filename)
        ):
            return True
        if member.filename.endswith((".xml", ".rels", ".hpf")):
            xml = ElementTree.fromstring(data)
            return (
                text_contains("".join(xml.itertext()))
                or text_contains(
                    "".join(
                        node.text or ""
                        for node in xml.iter()
                        if node.tag.rsplit("}", 1)[-1] in OFFICE_TEXT_RUNS
                    )
                )
                or any(
                    text_contains(value)
                    for node in xml.iter()
                    for value in node.attrib.values()
                )
            )
        return normalize is not None and any(
            text_contains(data.decode(encoding, errors="replace"))
            for encoding in TEXT_ENCODINGS
        )

    matches = []
    remaining_bytes = MAX_EXPANDED_BYTES
    remaining_members = MAX_ARCHIVE_MEMBERS

    def scan_archive(raw, prefix, depth, selected=None):
        nonlocal remaining_bytes, remaining_members
        if depth > MAX_NESTED_ARCHIVES:
            raise ValueError(f"{prefix}: ZIP nesting limit exceeded")
        if len(raw) > MAX_ARCHIVE_BYTES:
            raise ValueError(f"{prefix or path.name}: ZIP size limit exceeded")

        with ZipFile(BytesIO(raw)) as archive:
            if depth == 0:
                archive.getinfo(PACKAGE_PARTS[suffix])
            remaining_members -= len(archive.infolist())
            members = (
                [archive.getinfo(selected)]
                if selected is not None
                else archive.infolist()
            )
            # Count intermediate archives and all siblings against one expansion budget.
            remaining_bytes -= sum(member.file_size for member in members)
            if remaining_members < 0 or remaining_bytes < 0:
                raise ValueError(f"{prefix or path.name}: ZIP scan budget exceeded")
            start = len(matches)
            if selected is None and contains(archive.comment):
                matches.append(prefix + "ZIP comment")
            for member in members:
                location = prefix + member.filename
                if member.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise ValueError(f"{location}: unsupported ZIP compression")
                with archive.open(member) as stream:
                    data = stream.read(member.file_size + 1)
                if len(data) != member.file_size:
                    raise ValueError(f"{location}: incomplete ZIP member")
                if member_contains(member, data):
                    matches.append(location)
                extension = Path(member.filename).suffix.lower()
                named_archive = not member.is_dir() and (
                    extension in PACKAGE_PARTS or extension == ".zip"
                )
                if (
                    named_archive
                    or data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"))
                    or is_zipfile(BytesIO(data))
                ):
                    scan_archive(data, location + "!/", depth + 1)
            # Local ZIP headers can contain marker bytes missing from the central directory.
            if selected is None and len(matches) == start and contains(raw):
                matches.append(prefix + "ZIP archive bytes")

    with path.open("rb") as source:
        try:
            scan_archive(source.read(MAX_ARCHIVE_BYTES + 1), "", 0, part)
        except (RuntimeError, zlib.error) as error:
            raise ValueError(f"{path.name}: unreadable ZIP member: {error}") from error
    return matches


def prepare_fixtures(output, officecli):
    source = ROOT / "backend/tests/fixtures/documents"
    officecli = officecli.resolve(strict=True)
    output.mkdir(parents=True)

    def office(*args):
        subprocess.run([officecli, *args], check=True, stdout=subprocess.DEVNULL)

    for name in ("master.xlsx", "notice.hwp", "notice.hwpx"):
        shutil.copyfile(source / name, output / name)
    for name, content in {
        "body.txt": f"연락처 {BODY}\n",
        "body.md": f"**연락처** `{BODY}`\n",
        "body.csv": f"label,email\ncontact,{BODY}\n",
    }.items():
        (output / name).write_text(content, encoding="utf-8")

    docx = output / "body.docx"
    office("create", docx, "--minimal", "--locale", "en-US")
    office("add", docx, "/body", "--type", "paragraph", "--prop", f"text={BODY}")
    office("close", docx)
    author_docx = output / "author.docx"
    shutil.copyfile(docx, author_docx)
    office("set", author_docx, "/", "--prop", f"author={DOCX_AUTHOR}")
    office("close", author_docx)

    xlsx = output / "body.xlsx"
    shutil.copyfile(output / "master.xlsx", xlsx)
    runs = json.dumps([{"text": BODY}])
    office("add", xlsx, "/Sheet1/A5", "--type", "cell",
           "--prop", "type=richtext", "--prop", f"runs={runs}")
    office("close", xlsx)
    annotated_xlsx = output / "note.xlsx"
    shutil.copyfile(xlsx, annotated_xlsx)
    office("add", annotated_xlsx, "/Sheet1", "--type", "comment",
           "--prop", "ref=B4", "--prop", f"text={XLSX_NOTE}")
    office("close", annotated_xlsx)

    with ZipFile(output / "notice.hwpx") as original, ZipFile(output / "author.hwpx", "x") as marked:
        for entry in original.infolist():
            data = original.read(entry)
            if entry.filename == PACKAGE_PARTS[".hwpx"]:
                metadata = f'<opf:meta name="creator" content="{HWPX_AUTHOR}"/>'
                data = data.replace(b"</opf:metadata>", metadata.encode() + b"</opf:metadata>", 1)
            marked.writestr(entry, data)

    return {
        "fixtures": str(output),
        "sha256": {file.name: sha256(file) for file in sorted(output.iterdir())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    identity = commands.add_parser("identity", help="Compare an installed runtime manifest to a Git ref")
    identity.add_argument("manifest", type=Path)
    identity_ref = identity.add_mutually_exclusive_group()
    identity_ref.add_argument("--tag", help="Require this exact stable release tag")
    identity_ref.add_argument("--ref", default="HEAD", help="Check a development build against a Git ref")
    hashes = commands.add_parser("sha256", help="Record file digests before testing")
    hashes.add_argument("files", type=Path, nargs="+")
    unchanged = commands.add_parser("unchanged", help="Compare a file to its recorded SHA-256")
    unchanged.add_argument("expected")
    unchanged.add_argument("file", type=Path)
    workbook = commands.add_parser("edited-workbook", help="Check the exported XLSX from the manual edit")
    workbook.add_argument("file", type=Path)
    workbook.add_argument("officecli", type=Path)
    marker = commands.add_parser("marker", help="Check an exact synthetic marker in a file or ZIP members")
    marker.add_argument("state", choices=("present", "absent"))
    marker.add_argument("value")
    marker.add_argument("file", type=Path)
    marker.add_argument("--part", help="Restrict an original-file positive control to a named ZIP member")
    fixtures = commands.add_parser("fixtures", help="Generate synthetic inputs in a new directory")
    fixtures.add_argument("output", type=Path)
    fixtures.add_argument("officecli", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "identity":
            report = installed_identity(args.manifest, args.ref, args.tag)
        elif args.command == "sha256":
            report = {str(file): sha256(file) for file in args.files}
        elif args.command == "unchanged":
            digest = sha256(args.file)
            if digest != args.expected.lower():
                raise ValueError(f"{args.file}: expected {args.expected}, found {digest}")
            report = {str(args.file): digest}
        elif args.command == "edited-workbook":
            report = edited_workbook(args.file, args.officecli)
        elif args.command == "marker":
            if not args.value or args.part == "":
                raise ValueError("Use a nonempty marker and a nonempty ZIP member when specified")
            if args.state == "absent" and args.part is not None:
                raise ValueError("Scan all parts for absence")
            matches = marker_locations(args.file, args.value, args.part)
            if bool(matches) != (args.state == "present"):
                raise ValueError(f"{args.file}: expected marker {args.state}, found in {matches}")
            report = {"file": str(args.file), "marker": args.value, "matches": matches}
        else:
            report = prepare_fixtures(args.output, args.officecli)
    except (BadZipFile, ElementTree.ParseError, KeyError, OSError,
            RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Acceptance evidence check failed: {error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
