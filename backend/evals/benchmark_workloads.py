"""Fixed synthetic workloads for the POOKA performance harness."""

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID

from evals.benchmark_contract import FixtureMismatch, Unavailable, Variant, Workload, fingerprint
from evals.corpus_io import CORPUS, asset_path, read_json


def _fixture(name: str) -> tuple[str, Callable[[], bytes]]:
    reference = f"tests/fixtures/documents/{name}"
    digest: str = read_json(CORPUS / "manifest.json")["sha256"][reference]

    def load() -> bytes:
        with asset_path(reference).open("rb") as source:
            data = source.read((2 << 20) + 1)
        if len(data) > (2 << 20) or hashlib.sha256(data).hexdigest() != digest:
            raise FixtureMismatch("Synthetic fixture hash mismatch")
        return data

    return digest, load


def _dictionary() -> Workload:
    full_terms = tuple(f"가상법인{index:04d}호" for index in range(96))
    words = (*full_terms, "법인", "호")
    parts = tuple(full_terms[index % len(full_terms)] for index in range(1024))
    text = "".join(f"문서 {term} 발췌\n" for term in parts)
    offset = 3
    matches = []
    for part in parts:
        matches.extend(
            [
                (offset, offset + len(part), part),
                (offset + 2, offset + 4, "법인"),
                (offset + 8, offset + 9, "호"),
            ]
        )
        offset += len(part) + len("문서  발췌\n")

    def automaton() -> Callable[[], list[tuple[int, int, str]]]:
        import ahocorasick

        finder = ahocorasick.Automaton()
        for word in words:
            finder.add_word(word, word)
        finder.make_automaton()

        def lookup() -> list[tuple[int, int, str]]:
            return sorted((end - len(word) + 1, end + 1, word) for end, word in finder.iter(text))

        return lookup

    def rust_automaton() -> Callable[[], list[tuple[int, int, str]]]:
        from ahocorasick_rs import AhoCorasick

        finder = AhoCorasick(words)

        def lookup() -> list[tuple[int, int, str]]:
            return sorted(
                (start, end, words[index])
                for index, start, end in finder.find_matches_as_indexes(text, overlapping=True)
            )

        return lookup

    def string_find() -> Callable[[], list[tuple[int, int, str]]]:
        def lookup() -> list[tuple[int, int, str]]:
            spans = []
            for word in words:
                start = text.find(word)
                while start != -1:
                    spans.append((start, start + len(word), word))
                    start = text.find(word, start + 1)
            return sorted(spans)

        return lookup

    return Workload(
        "privacy.dictionary_exact",
        "Exact overlapping Unicode substring lookup with code point offsets; index construction excluded",
        fingerprint([text, words]),
        len(matches),
        matches,
        (
            Variant("pyahocorasick", automaton, ("pyahocorasick",)),
            Variant("ahocorasick_rs", rust_automaton, ("ahocorasick-rs",)),
            Variant("python_str_find", string_find, version="CPython stdlib"),
        ),
    )


def _protected_text() -> Workload:
    term = "가상별칭상사"
    terms = {term: "ORG"}
    text = f"발췌 {term} 대표번호 010-0000-0000입니다.\n" * 120

    def prepare() -> Callable[[], tuple[int, bool, bool]]:
        from pipeline.privacy import TOKEN, DocumentVault

        def protect() -> tuple[int, bool, bool]:
            with DocumentVault(terms) as vault:
                masked = vault.mask(text)
                restored = vault.restore(masked)
            return (
                len(TOKEN.findall(masked)),
                term not in masked and "010-0000-0000" not in masked,
                restored == text,
            )

        return protect

    return Workload(
        "privacy.text_roundtrip",
        "New local vault, masking and restoration of one synthetic text; no NER or model",
        fingerprint([text, terms]),
        1,
        (240, True, True),
        (Variant("pooka_privacy", prepare, ("pyahocorasick", "rapidfuzz")),),
    )


def _protected_csv() -> Workload:
    raw = ("title,value\n" + "synthetic,amber-finch\n" * 200).encode()
    pattern = re.compile("amber-finch")
    extension = ".csv"

    def detect(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in pattern.finditer(text)]

    def prepare() -> Callable[[], tuple[int, bool, bool]]:
        from pipeline.file_pseudonyms import Vault, mask, restore

        def protect() -> tuple[int, bool, bool]:
            vault = Vault()
            protected, report = mask(raw, extension, detect=detect, vault=vault)
            restored, _ = restore(protected, extension, vault=vault)
            return report.changed, b"amber-finch" not in protected, restored == raw

        return protect

    return Workload(
        "files.csv_roundtrip",
        "CSV masking, output rescan, and restoration; local synthetic detector, in-memory vault",
        fingerprint([hashlib.sha256(raw).hexdigest(), extension, pattern.pattern, pattern.flags]),
        1,
        (200, True, True),
        (Variant("pooka_file_pseudonyms", prepare, ("lxml",)),),
    )


def _workbook() -> Workload:
    digest, load = _fixture("master.xlsx")
    addresses = [("Sheet1", "A4"), ("Sheet1", "B4")]

    def pooka() -> Callable[[], list[Any]]:
        from pipeline.workbook import inspect_targets

        source = load()
        return lambda: [target.expected_value for target in inspect_targets(source, addresses)]

    def openpyxl_adapter() -> Callable[[], list[Any]]:
        from openpyxl import load_workbook

        source = load()

        def read() -> list[Any]:
            workbook = load_workbook(io.BytesIO(source), read_only=True, data_only=True)
            try:
                return [workbook[sheet][cell].value for sheet, cell in addresses]
            finally:
                workbook.close()

        return read

    return Workload(
        "workbook.xlsx_selected_read",
        "Read two exact scalar cells per XLSX open; POOKA also validates and computes metadata",
        fingerprint([digest, addresses]),
        len(addresses),
        ["가상거래처", 12000],
        (
            Variant("pooka_lxml", pooka, ("lxml",)),
            Variant("openpyxl_read_only", openpyxl_adapter, ("openpyxl",), same_timing_scope=False),
        ),
    )


def _hancom() -> Workload:
    digest, load = _fixture("notice.hwpx")

    def prepare() -> Callable[[], list[Any]]:
        from pipeline.contracts import Evidence
        from pipeline.sources import extract

        source = load()

        def read() -> list[Any]:
            result = extract(UUID(int=0), "hwpx", source, None)
            return [
                result.extraction_status,
                len(result.units),
                [
                    [unit.text, unit.location, unit.exact]
                    for unit in result.units
                    if isinstance(unit, Evidence) and unit.text in {"가상거래처", "15000"}
                ],
            ]

        return read

    return Workload(
        "documents.hwpx_evidence",
        "Parse a synthetic HWPX table with field coordinates; no browser, CLI or inference",
        digest,
        1,
        [
            "complete",
            7,
            [
                [
                    "가상거래처",
                    "section 1 / table 1 (row 2, col 1) / span 1x1 / paragraph 6 [0,5)",
                    True,
                ],
                [
                    "15000",
                    "section 1 / table 1 (row 2, col 2) / span 1x1 / paragraph 7 [0,5)",
                    True,
                ],
            ],
        ],
        (Variant("pooka_lxml", prepare, ("lxml",)),),
    )


def _recurrence() -> Workload:
    due = datetime(2026, 11, 25, 9, tzinfo=UTC)
    dst = datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    period = 5
    repetitions = 120
    cases = [
        (due, due - timedelta(seconds=1), period, "UTC", None, None, None),
        (due, due + timedelta(seconds=20), period, "UTC", None, None, None),
        (due, due + timedelta(minutes=12), period, "UTC", None, None, due),
        (dst, dst, 1440, "America/New_York", "02:30", None, None),
    ]
    expected = [
        None,
        ("2026-11-25T09:05:00+00:00", 0, "2026-11-25T09:00:00+00:00"),
        ("2026-11-25T09:15:00+00:00", 3, None),
        ("2026-03-09T06:30:00+00:00", 0, "2026-03-08T07:30:00+00:00"),
    ]

    def prepare() -> Callable[[], list[Any]]:
        from pipeline.schedule import plan_occurrence

        def plan() -> list[Any]:
            results: list[Any] = []
            for _ in range(repetitions):
                current = [
                    plan_occurrence(
                        start, now, interval, zone, clock, weekday, recovered_at=recovery
                    )
                    for start, now, interval, zone, clock, weekday, recovery in cases
                ]
                results.extend(
                    None
                    if item is None
                    else (item.next_due.isoformat(), item.missed_count, item.occurrence)
                    for item in current
                )
            return results

        return plan

    return Workload(
        "schedule.recurrence",
        "Interval due boundary, restart recovery, and local-clock spring DST; no SQLite worker",
        fingerprint(
            [
                repetitions,
                [
                    (
                        start.isoformat(),
                        now.isoformat(),
                        interval,
                        zone,
                        clock,
                        weekday,
                        recovery.isoformat() if recovery else None,
                    )
                    for start, now, interval, zone, clock, weekday, recovery in cases
                ],
            ]
        ),
        repetitions * len(expected),
        expected * repetitions,
        (Variant("pooka_zoneinfo", prepare, version="CPython zoneinfo"),),
    )


def _sqlite() -> Workload:
    transactions = 64
    payload = "synthetic record"
    expected = [(index, payload) for index in range(transactions)]

    def prepare(connect: Callable[[str], Any]) -> Callable[[], list[tuple[int, str]]]:
        def write() -> list[tuple[int, str]]:
            with TemporaryDirectory(prefix="pooka-bench-sqlite-") as folder:
                path = Path(folder) / "bench.sqlite3"
                conn = connect(str(path))
                try:
                    mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
                    conn.execute("PRAGMA synchronous=FULL")
                    synchronous = conn.execute("PRAGMA synchronous").fetchone()[0]
                    if (mode, synchronous) != ("wal", 2):
                        raise Unavailable("Required SQLite WAL/FULL is unavailable")
                    conn.execute(
                        "CREATE TABLE records (id INTEGER PRIMARY KEY, content TEXT NOT NULL)"
                    )
                    for i in range(transactions):
                        conn.execute("BEGIN IMMEDIATE")
                        conn.execute("INSERT INTO records VALUES (?, ?)", (i, payload))
                        conn.execute("COMMIT")
                finally:
                    conn.close()
                reopened = connect(str(path))
                try:
                    return list(reopened.execute("SELECT id, content FROM records ORDER BY id"))
                finally:
                    reopened.close()

        return write

    def stdlib() -> Callable[[], list[tuple[int, str]]]:
        return prepare(lambda path: sqlite3.connect(path, isolation_level=None))

    def apsw_adapter() -> Callable[[], list[tuple[int, str]]]:
        import apsw

        return prepare(apsw.Connection)

    def apsw_version() -> str:
        import apsw

        return apsw.sqlitelibversion()

    return Workload(
        "storage.sqlite_durable_write",
        "Fresh on-disk SQLite WAL + synchronous=FULL, one write per transaction, close and reopen; includes setup",
        fingerprint([transactions, payload, "WAL", "FULL", "BEGIN IMMEDIATE"]),
        transactions,
        expected,
        (
            Variant("sqlite3", stdlib, version=sqlite3.sqlite_version),
            Variant("apsw", apsw_adapter, ("apsw",), apsw_version),
        ),
    )


def _ocr() -> Workload:
    digest, load = _fixture("notice-image.png")
    script = (
        Path(__file__).resolve().parents[1] / "app" / "services" / "documents" / "ocr_worker.py"
    )

    def run(command: list[str], data: bytes | None = None) -> bytes:
        with TemporaryDirectory(prefix="pooka-bench-ocr-") as folder:
            env = {
                k: os.environ[k]
                for k in ("SYSTEMROOT", "WINDIR", "PATH", "LANG")
                if k in os.environ
            }
            env.update(
                HOME=folder,
                TMPDIR=folder,
                TEMP=folder,
                TMP=folder,
                OMP_THREAD_LIMIT="2",
                OMP_NUM_THREADS="2",
            )
            return subprocess.run(
                command,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=folder,
                env=env,
                timeout=45,
                check=True,
            ).stdout

    def rapid() -> Callable[[], list[str]]:
        import sys

        source = load()

        def recognize() -> list[str]:
            rows = json.loads(run([sys.executable, "-I", str(script)], source))
            return [row["text"] for row in rows]

        return recognize

    def tesseract_path() -> str:
        binary = shutil.which("tesseract")
        if not binary:
            raise Unavailable("Tesseract executable is not on PATH")
        return binary

    def tesseract() -> Callable[[], list[str]]:
        binary = tesseract_path()
        source = load()
        if "eng" not in run([binary, "--list-langs"]).decode().splitlines():
            raise Unavailable("Tesseract eng data is missing")

        def recognize() -> list[str]:
            text = run([binary, "stdin", "stdout", "-l", "eng", "--psm", "6"], source).decode()
            return [line.strip() for line in text.splitlines() if line.strip()]

        return recognize

    def tesseract_version() -> str:
        return run([tesseract_path(), "--version"]).decode().splitlines()[0]

    return Workload(
        "image.ocr_text_cold",
        "Cold worker process on one synthetic English/digit PNG; exact lines only, excludes masking and Korean OCR",
        digest,
        1,
        ["Quote 15000", "010-1234-5678"],
        (
            Variant("pooka_rapidocr", rapid, ("rapidocr", "onnxruntime", "pillow")),
            Variant("tesseract_eng", tesseract, version=tesseract_version, same_timing_scope=False),
        ),
    )


def workloads() -> tuple[Workload, ...]:
    return (
        _dictionary(),
        _protected_text(),
        _protected_csv(),
        _workbook(),
        _hancom(),
        _recurrence(),
        _sqlite(),
        _ocr(),
    )
