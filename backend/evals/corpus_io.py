"""Load the local v1 fixture set and compare an adapter's observation to its oracle."""

import argparse
import hashlib
import io
import json
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile, ZipInfo

from evals.corpus_png import same_redacted_png

BACKEND = Path(__file__).resolve().parents[1]
CORPUS = BACKEND / "evals/corpus/v1"
CASE_FIELDS = {
    "case_id",
    "schema_version",
    "stage",
    "tdd_ids",
    "input",
    "upstream_fixture",
    "expected",
    "effects",
}


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate JSON key")
        fields[key] = value
    return fields


def _invalid_number(_: str) -> None:
    raise ValueError("non-finite JSON number")


def read_json(path: Path) -> Any:
    return json.loads(
        path.read_bytes(), object_pairs_hook=_unique_keys, parse_constant=_invalid_number
    )


def references(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        if "$file" in value:
            yield value["$file"]
        for child in value.values():
            yield from references(child)
    elif isinstance(value, list):
        for child in value:
            yield from references(child)


def asset_path(name: str) -> Path:
    path = (BACKEND / name).resolve()
    if not any(path.is_relative_to(root) for root in (CORPUS, BACKEND / "tests/fixtures")):
        raise ValueError("fixture reference outside the corpus")
    if path.relative_to(BACKEND).as_posix() != name:
        raise ValueError("fixture reference must be a canonical backend-relative path")
    return path


def asset_bytes(name: str) -> bytes:
    source = asset_path(name)
    if not source.name.endswith(".docx.parts.json"):
        return source.read_bytes()
    result = io.BytesIO()
    with ZipFile(result, "w") as archive:
        for member, xml in read_json(source).items():
            archive.writestr(ZipInfo(member), xml)
    return result.getvalue()


def load_cases(suite: str | None = None) -> dict[str, dict[str, Any]]:
    manifest = read_json(CORPUS / "manifest.json")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ValueError("unsupported manifest version")
    suites = manifest["suites"]
    if suite is not None:
        suites = [name for name in suites if Path(name).parent.name == suite]
        if len(suites) != 1:
            raise ValueError(f"unknown or ambiguous corpus suite: {suite}")
    files = set(suites)
    cases = {}
    for name in suites:
        records = read_json(asset_path(name))
        if not isinstance(records, list) or not records:
            raise ValueError(f"{name}: empty or invalid case list")
        for row in records:
            if (
                set(row) != CASE_FIELDS
                or type(row["schema_version"]) is not int
                or row["schema_version"] != 1
            ):
                raise ValueError(f"{name}: invalid v1 case fields")
            key = row["case_id"]
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", key)
                or key in cases
            ):
                raise ValueError(f"{name}: invalid or duplicate case ID")
            if not isinstance(row["stage"], str) or not row["stage"]:
                raise ValueError(f"{key}: missing stage")
            if (
                not isinstance(row["tdd_ids"], list)
                or not row["tdd_ids"]
                or not all(
                    isinstance(i, str) and re.fullmatch(r"[A-Z][A-Z0-9]*-\d+", i)
                    for i in row["tdd_ids"]
                )
            ):
                raise ValueError(f"{key}: invalid TDD IDs")
            if not all(
                isinstance(row[f], dict)
                for f in ("input", "upstream_fixture", "expected", "effects")
            ):
                raise ValueError(f"{key}: expected objects")
            if not (row["input"] and row["expected"] and row["effects"]) or any(
                type(v) is not int or v < 0 for v in row["effects"].values()
            ):
                raise ValueError(f"{key}: missing input, oracle or effect count")
            cases[key] = row
            files.update(references(row))
    pinned = set(manifest["sha256"])
    if not files <= pinned or (suite is None and files != pinned):
        raise ValueError("fixture references differ from the pinned inventory")
    for name in sorted(files):
        if hashlib.sha256(asset_path(name).read_bytes()).hexdigest() != manifest["sha256"][name]:
            raise ValueError(f"{name}: SHA-256 mismatch")
    return cases


def _changed_formula(before: bytes, after: bytes) -> str | None:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

    def formulas(sheet: bytes) -> dict[str, list[bytes]]:
        return {
            cell.attrib["r"]: [ElementTree.tostring(formula) for formula in cell.findall(ns + "f")]
            for cell in ElementTree.fromstring(sheet).iter(ns + "c")
            if "r" in cell.attrib and cell.find(ns + "f") is not None
        }

    original, candidate = formulas(before), formulas(after)
    return next(
        (
            cell
            for cell in sorted(original.keys() | candidate.keys())
            if original.get(cell) != candidate.get(cell)
        ),
        None,
    )


def _canonical_worksheet(data: bytes) -> str:
    return ElementTree.canonicalize(data, with_comments=True)


def workbook_difference(
    before: ZipFile,
    after: ZipFile,
    *,
    canonicalize_sheet1: Callable[[bytes], str | bytes] = _canonical_worksheet,
) -> str | None:
    """Compare v1 workbooks with one edited sheet and byte-identical untouched parts."""
    names = before.namelist()
    if sorted(names) != sorted(after.namelist()) or len(names) != len(set(names)):
        return "workbook package entries changed"
    for name in names:
        old, new = before.read(name), after.read(name)
        if old == new:
            continue
        if name != "xl/worksheets/sheet1.xml":
            return f"{name}: package part changed"
        if canonicalize_sheet1(old) != canonicalize_sheet1(new):
            formula_cell = _changed_formula(old, new)
            if formula_cell is not None:
                return f"{name}: {formula_cell} formula changed"
            return f"{name}: worksheet content changed"
    return None


def _same_artifact(golden: Path, actual: Path) -> bool:
    if golden.suffix == ".png":
        return same_redacted_png(golden, actual)
    if golden.suffix != ".xlsx":
        return golden.read_bytes() == actual.read_bytes()
    with ZipFile(golden) as left, ZipFile(actual) as right:
        return workbook_difference(left, right) is None


def difference(expected: Any, actual: Any, artifact_dir: Path, path: str = "$") -> str | None:
    """First mismatch, including type. Diagnostics contain field paths, never observed values."""
    if isinstance(expected, dict) and set(expected) == {"$file"}:
        if (
            not isinstance(actual, dict)
            or set(actual) != {"$artifact"}
            or not isinstance(actual["$artifact"], str)
        ):
            return f"{path}: expected an observed artifact"
        relative = Path(actual["$artifact"])
        candidate = (artifact_dir / relative).resolve()
        if relative.is_absolute() or not candidate.is_relative_to(artifact_dir.resolve()):
            return f"{path}: invalid artifact location"
        try:
            matches = _same_artifact(asset_path(expected["$file"]), candidate)
        except (OSError, ValueError, BadZipFile, ElementTree.ParseError):
            matches = False
        return None if matches else f"{path}: artifact mismatch"
    if type(expected) is not type(actual):
        return f"{path}: type mismatch"
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            return f"{path}: field set mismatch"
        for key, value in expected.items():
            if error := difference(value, actual[key], artifact_dir, f"{path}.{key}"):
                return error
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return f"{path}: length mismatch"
        for index, value in enumerate(expected):
            if error := difference(value, actual[index], artifact_dir, f"{path}[{index}]"):
                return error
    elif expected != actual:
        return f"{path}: value mismatch"
    return None


def compare(case: dict[str, Any], observation: dict[str, Any], artifact_dir: Path) -> str | None:
    golden = {"case_id": case["case_id"], "output": case["expected"], "effects": case["effects"]}
    return difference(golden, observation, artifact_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="list case IDs and stages")
    mode.add_argument("--show", metavar="CASE_ID", help="show one synthetic input and oracle")
    mode.add_argument(
        "--compare", metavar="OBSERVATION", type=Path, help="compare a local JSON observation"
    )
    args = parser.parse_args()
    try:
        cases = load_cases()
        if args.list:
            for key, row in cases.items():
                print(key, row["stage"])
        elif args.show:
            print(json.dumps(cases[args.show], indent=2, ensure_ascii=False))
        elif args.compare:
            observation = read_json(args.compare)
            if not isinstance(observation, dict) or not isinstance(observation.get("case_id"), str):
                raise ValueError("observation requires a case_id")
            case = cases[observation["case_id"]]
            if error := compare(case, observation, args.compare.parent):
                print(f"{case['case_id']}: {error}", file=sys.stderr)
                return 1
            print(f"{case['case_id']} matched")
        else:
            print(f"Verified {len(cases)} v1 case records and their fixture hashes.")
    except KeyError:
        print("Missing contract field or unknown case ID.", file=sys.stderr)
        return 2
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"Invalid corpus or observation: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
