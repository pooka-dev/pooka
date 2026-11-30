"""Read explicitly registered, room-local price notices and resolve each requested item."""

import asyncio
import json
import re
from collections import OrderedDict
from contextlib import suppress
from datetime import date, timedelta
from threading import Lock
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.document import WorkbookHead
from app.schemas.monitor import NoticeScope
from app.services.file_storage import file_signature, fingerprint, get_file_storage
from pipeline.contracts.workbook import WorkbookError
from pipeline.proposal import won_amount
from pipeline.workbook.ooxml import MAIN, digest, package, value_of, worksheet, xml

_PERIOD = re.compile(r"(\d{4}-\d{2}-\d{2})\s*~\s*(종료일 없음|\d{4}-\d{2}-\d{2})")
_LABEL = re.compile(r"(.+?)\s+단가\s+(.+)")
_FIELDS = (
    "출처",
    "거래처",
    "항목",
    "개정",
    "게시일",
    "효력 기간",
    "대체 개정",
    "철회일",
    "승계 항목",
)


class Price(BaseModel):
    value: int
    text: str
    location: str


class Candidate(BaseModel):
    id: UUID
    filename: str
    sha256: str = ""
    origin: str = ""
    vendor: str = ""
    revision: str = ""
    posted: date | None = None
    start: date | None = None
    end: date | None = None
    withdrawn: date | None = None
    has_unstructured_note: bool = False
    claims_same_period: bool = False
    inherited: list[str] = Field(default_factory=list)
    replaces: str = ""
    prices: dict[str, Price] = Field(default_factory=dict)
    reason: str = ""


class Assessment(BaseModel):
    schema_version: int = 1
    business_date: date
    candidates: list[Candidate]
    selected: dict[str, UUID]
    reason: str

    def version(self) -> str:
        comparable = self.model_dump(
            mode="json", include={"schema_version", "business_date", "candidates"}
        )
        comparable["candidates"] = [
            c for c in comparable["candidates"] if c["reason"] != "DISMISSED"
        ]
        data = json.dumps(
            comparable,
            sort_keys=True,
            ensure_ascii=False,
        )
        return digest(data.encode())


def _lines(kind: str, data: bytes) -> list[tuple[str, str]]:
    if kind == "text":
        if len(data) > 512_000:
            raise ValueError
        rows = data.decode("utf-8-sig").splitlines()
        if len(rows) > 512:
            raise ValueError
        return [(f"line {i}", line.strip()) for i, line in enumerate(rows, 1) if line.strip()]
    with package(data) as archive:
        _, root = worksheet(archive, "공지")
        cells = root.findall(f"{MAIN}sheetData/{MAIN}row/{MAIN}c")
        if len(cells) > 512 or root.find(f"{MAIN}mergeCells") is not None:
            raise ValueError
        rows = []
        shared = (
            xml(archive, "xl/sharedStrings.xml").findall(MAIN + "si")
            if "xl/sharedStrings.xml" in archive.namelist()
            else []
        )
        book = xml(archive, "xl/workbook.xml").find(MAIN + "workbookPr")
        modern_epoch = book is not None and book.get("date1904", "0") in {"1", "true"}
        styles = xml(archive, "xl/styles.xml") if "xl/styles.xml" in archive.namelist() else None
        xfs = [] if styles is None else styles.findall(f"{MAIN}cellXfs/{MAIN}xf")
        custom = (
            {}
            if styles is None
            else {
                f.get("numFmtId"): f.get("formatCode", "").lower()
                for f in styles.findall(f"{MAIN}numFmts/{MAIN}numFmt")
            }
        )
        table: dict[int, dict[str, str]] = {}
        for cell in cells:
            address = cell.get("r", "")
            match = re.fullmatch(r"([ABC])([1-9][0-9]{0,6})", address)
            if not match or cell.find(MAIN + "f") is not None:
                raise ValueError
            record = table.setdefault(int(match[2]), {})
            if match[1] in record:
                raise ValueError
            if cell.get("t") == "d":
                value = date.fromisoformat(cell.findtext(MAIN + "v", "")).isoformat()
            else:
                value = value_of(archive, cell, shared_strings=shared)
            if type(value) is int and cell.get("s") is not None:
                style = int(cell.get("s"))
                if not 0 <= style < len(xfs):
                    raise ValueError
                fmt = xfs[style].get("numFmtId", "0")
                if fmt in {"14", "15", "16", "17"} or custom.get(fmt) in {
                    "yyyy-mm-dd",
                    "yyyy/mm/dd",
                    "m/d/yy",
                    "mm/dd/yyyy",
                }:
                    if not 0 <= value <= 2958465 or (not modern_epoch and value == 60):
                        raise ValueError
                    epoch = date(1904, 1, 1) if modern_epoch else date(1899, 12, 31)
                    value = (
                        epoch + timedelta(days=value - int(not modern_epoch and value > 60))
                    ).isoformat()
            if value is not None:
                record[match[1]] = str(value).strip()
        for index, record in sorted(table.items()):
            if not record:
                continue
            if set(record) == {"A"}:
                rows.append((f"공지!A{index}", record["A"]))
            elif set(record) == {"A", "B"} and record["A"] in _FIELDS:
                rows.append((f"공지!B{index}", f"{record['A']} {record['B']}"))
            elif set(record) == {"A", "B", "C"} and record["A"] == "효력 기간":
                rows.append((f"공지!B{index}:C{index}", f"효력 기간 {record['B']} ~ {record['C']}"))
            elif set(record) == {"A", "B", "C"} and record["B"] == "단가":
                rows.append((f"공지!C{index}", f"{record['A']} 단가 {record['C']}"))
            else:
                raise ValueError
        return rows


def _price(text: str, location: str, amount: str) -> Price:
    value = won_amount(amount)
    if value is None:
        raise ValueError
    return Price(value=value, text=text, location=location)


def parse(candidate: Candidate, kind: str, data: bytes) -> Candidate:
    candidate.sha256 = digest(data)
    try:
        fields = {}
        prices = {}
        bare = []
        for location, text in _lines(kind, data):
            if len(text) > 2048:
                raise ValueError
            if text in {"단가 공지", "검증용 합성 단가 공지"}:
                continue
            if text.startswith("비고 "):
                candidate.has_unstructured_note = True
                continue
            key = next((k for k in _FIELDS if text.startswith(k + " ")), None)
            if key:
                if key in fields:
                    raise ValueError
                fields[key] = " ".join(text[len(key) :].split())
            elif match := _LABEL.fullmatch(text):
                item = match[1].strip()
                if item in prices:
                    raise ValueError
                prices[item] = _price(text, location, match[2])
            elif match := re.fullmatch(
                r"이 정정 공지는 같은 효력 기간의 (.+?)(?:을|를) 대체합니다\.", text
            ):
                if "대체 개정" in fields:
                    raise ValueError
                fields["대체 개정"] = match[1]
                candidate.claims_same_period = True
            elif won_amount(text) is not None:
                bare.append(_price(text, location, text))
            elif text.endswith("."):
                candidate.has_unstructured_note = True
            else:
                raise ValueError
        candidate.origin = fields.get("출처", "")
        candidate.vendor = fields["거래처"]
        candidate.revision = fields["개정"]
        candidate.posted = date.fromisoformat(fields["게시일"])
        period = _PERIOD.fullmatch(fields["효력 기간"])
        if not period:
            raise ValueError
        candidate.start = date.fromisoformat(period[1])
        candidate.end = None if period[2] == "종료일 없음" else date.fromisoformat(period[2])
        if candidate.end and candidate.end < candidate.start:
            raise ValueError
        candidate.replaces = fields.get("대체 개정", "")
        if "승계 항목" in fields:
            candidate.inherited = [item.strip() for item in fields["승계 항목"].split(",")]
            if not candidate.replaces or not all(candidate.inherited):
                raise ValueError
        if "철회일" in fields:
            candidate.withdrawn = date.fromisoformat(fields["철회일"])
        if bare or "항목" in fields:
            if prices or len(bare) != 1:
                raise ValueError
            prices[fields["항목"]] = bare[0]
        if not prices:
            raise ValueError
        candidate.prices = prices
    except (KeyError, TypeError, ValueError, OverflowError, WorkbookError):
        candidate.reason = "INVALID_NOTICE"
    return candidate


def resolve(
    scope: NoticeScope, day: date, candidates: list[Candidate], choices: dict[str, UUID]
) -> Assessment:
    selected = {}
    reasons = []
    requested = {target.item for target in scope.targets}
    for c in candidates:
        if c.reason:
            reasons.append(c.reason)
        elif (
            c.vendor != " ".join(scope.vendor.split())
            or not requested.intersection(c.prices.keys() | set(c.inherited))
            or c.origin not in {"", "미표기", " ".join(scope.origin.split())}
        ):
            c.reason = "OUT_OF_SCOPE"
        elif (
            not c.start or day < c.start or (c.end and day > c.end) or (c.posted and day < c.posted)
        ):
            c.reason = "OUTSIDE_PERIOD"
        elif c.withdrawn and c.withdrawn <= day:
            c.reason = "WITHDRAWN"
        elif c.origin in {"", "미표기"}:
            c.reason = "UNVERIFIED_ORIGIN"
    active = [c for c in candidates if not c.reason]
    superseded_by_item: dict[str, set[UUID]] = {item: set() for item in requested}
    for correction in active:
        if not correction.replaces:
            continue
        parents = [
            c
            for c in candidates
            if c.reason in {"", "OUTSIDE_PERIOD", "WITHDRAWN"}
            and c.id != correction.id
            and c.revision == correction.replaces
            and c.origin == correction.origin
            and c.vendor == correction.vendor
        ]
        parent = parents[0] if len(parents) == 1 else None
        inherited = set(correction.inherited)
        supported = (
            parent is not None
            and parent.origin == correction.origin
            and parent.posted
            and correction.posted
            and parent.posted < correction.posted
            and parent.start
            and correction.start
            and correction.posted <= correction.start <= parent.start
            and (not correction.end or (parent.end and correction.end >= parent.end))
            and (
                not correction.claims_same_period
                or (correction.start, correction.end) == (parent.start, parent.end)
            )
            and requested <= (correction.prices.keys() | inherited)
            and inherited <= parent.prices.keys()
            and not inherited.intersection(correction.prices)
            and not correction.has_unstructured_note
            and correction.revision != correction.replaces
        )
        if not supported:
            if not requested <= choices.keys():
                reasons.append("AMBIGUOUS_REPLACEMENT")
            continue
        assert parent is not None
        for item in requested.intersection(correction.prices):
            superseded_by_item[item].add(parent.id)
    for item in sorted(requested):
        eligible = [c for c in candidates if not c.reason and item in c.prices]
        eligible = [c for c in eligible if c.id not in superseded_by_item[item]]
        explicit = choices.get(item)
        if explicit:
            eligible = [c for c in eligible if c.id == explicit]
        elif any(c.reason == "UNVERIFIED_ORIGIN" and item in c.prices for c in candidates):
            reasons.append("UNVERIFIED_ORIGIN")
        if len(eligible) == 1:
            if not explicit and eligible[0].has_unstructured_note:
                reasons.append("UNSTRUCTURED_NOTE")
            selected[item] = eligible[0].id
        else:
            reasons.append("AMBIGUOUS_EFFECT" if eligible else "NO_EFFECTIVE_NOTICE")
    return Assessment(
        business_date=day, candidates=candidates, selected=selected, reason=next(iter(reasons), "")
    )


MAX_NOTICE_FILES = 256
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_REVIEW_BYTES = 32 * 1024 * 1024
_PARSE_CACHE: OrderedDict[tuple[str, str], tuple[Candidate, tuple[str, ...]]] = OrderedDict()
_CACHE_LOCK = Lock()


class ReviewLimit(Exception):
    pass


class Oversized(Exception):
    pass


def _read(file: ChatFile, remaining: int) -> bytes:
    path = get_file_storage().get_full_path(file.storage_path)
    if not path:
        raise FileNotFoundError
    if path.stat().st_size > MAX_FILE_BYTES:
        raise Oversized
    limit = min(remaining, MAX_FILE_BYTES)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ReviewLimit
    return data


def _cached(file: ChatFile, data: bytes) -> tuple[Candidate, tuple[str, ...]]:
    key = (file.file_type, digest(data))
    with _CACHE_LOCK:
        value = _PARSE_CACHE.get(key)
        if value is not None:
            _PARSE_CACHE.move_to_end(key)
    if value is None:
        parsed = parse(Candidate(id=file.id, filename=file.filename), file.file_type, data)
        lines: tuple[str, ...] = ()
        if parsed.reason == "INVALID_NOTICE":
            with suppress(ValueError, TypeError, OverflowError, WorkbookError):
                lines = tuple(
                    " ".join(text.split())
                    for _, text in _lines(file.file_type, data)
                    if len(text) <= 2048
                )
        value = (parsed, lines)
        with _CACHE_LOCK:
            _PARSE_CACHE[key] = value
            if len(_PARSE_CACHE) > 64:
                _PARSE_CACHE.popitem(last=False)
    parsed, lines = value
    return parsed.model_copy(update={"id": file.id, "filename": file.filename}, deep=True), lines


def _possibly_in_scope(lines: tuple[str, ...], scope: NoticeScope) -> bool:
    origins = {line.removeprefix("출처 ") for line in lines if line.startswith("출처 ")}
    items = {t.item for t in scope.targets}
    return (
        "거래처 " + " ".join(scope.vendor.split()) in lines
        and (not origins or bool(origins.intersection({"미표기", " ".join(scope.origin.split())})))
        and any(line.startswith(("개정 ", "효력 기간 ")) for line in lines)
        and any(
            line == "항목 " + item or line.startswith(item + " 단가 ")
            for item in items
            for line in lines
        )
    )


async def _unregistered(
    file: ChatFile,
    scope: NoticeScope,
    day: date,
    registered: set[str],
    dismissed: set[str],
    remaining: int,
) -> tuple[Candidate | None, int]:
    path = get_file_storage().get_full_path(file.storage_path)
    if not path:
        return None, 0
    stat = path.stat()
    stamp = file.content_fingerprint
    sha = stamp["sha256"] if stamp and stamp["signature"] == file_signature(stat) else ""
    oversized = stat.st_size > MAX_FILE_BYTES
    consumed = 0
    if oversized and not sha and dismissed and stat.st_size <= remaining:
        # Verify an upgraded or replaced attachment once before applying an existing dismissal.
        try:
            fresh = await asyncio.to_thread(fingerprint, path)
            file.content_fingerprint = fresh
            sha = fresh["sha256"]
        except OSError:
            pass
        consumed = stat.st_size

    data = None
    if not oversized and sha not in registered and sha not in dismissed:
        data = await asyncio.to_thread(_read, file, remaining)
        consumed = len(data)
        sha = digest(data)
        if not stamp and file_signature(path.stat()) == file_signature(stat):
            file.content_fingerprint = {"signature": file_signature(stat), "sha256": sha}

    candidate = Candidate(id=file.id, filename=file.filename, sha256=sha)
    if sha in dismissed:
        candidate.reason = "DISMISSED"
    elif sha in registered:
        return None, consumed
    elif oversized:
        candidate.reason = "OVERSIZED"
    elif data is not None:
        candidate, lines = await asyncio.to_thread(_cached, file, data)
        if candidate.reason == "INVALID_NOTICE":
            if not _possibly_in_scope(lines, scope):
                return None, consumed
        elif candidate.reason or resolve(scope, day, [candidate], {}).candidates[0].reason not in {
            "",
            "UNVERIFIED_ORIGIN",
        }:
            return None, consumed
        candidate.reason = "REGISTRATION_REQUIRED"
    return candidate, consumed


async def assess(
    db: AsyncSession,
    room: UUID,
    scope: NoticeScope,
    day: date,
    choices: dict[str, UUID],
    *,
    pins: dict[str, str],
    dismissed: dict[str, str],
    pending: set[str],
) -> Assessment:
    attachments = (
        select(ChatFile)
        .options(
            load_only(
                ChatFile.id,
                ChatFile.filename,
                ChatFile.file_type,
                ChatFile.storage_path,
                ChatFile.content_fingerprint,
            )
        )
        .join(Message, ChatFile.message_id == Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.id == room, Conversation.user_id == ChatFile.user_id)
    )
    files = {
        f.id: f for f in await db.scalars(attachments.where(ChatFile.id.in_(scope.source_ids)))
    }
    candidates: list[Candidate] = []
    informational: list[Candidate] = []
    remaining = MAX_REVIEW_BYTES
    dismissed_hashes = set(dismissed.values())
    registered_hashes = set(pins.values())

    def over_limit() -> Assessment:
        return Assessment(
            business_date=day,
            candidates=candidates + informational,
            selected={},
            reason="NOTICE_SCAN_LIMIT",
        )

    if len(scope.source_ids) > MAX_NOTICE_FILES:
        return over_limit()
    seen = set()
    for file_id in scope.source_ids:
        file = files.get(file_id)
        candidate = Candidate(id=file_id, filename=file.filename if file else "")
        if not file or (file.file_type, file.filename.lower().rsplit(".", 1)[-1]) not in {
            ("text", "txt"),
            ("xlsx", "xlsx"),
        }:
            candidate.reason = "SOURCE_UNAVAILABLE"
        else:
            try:
                data = await asyncio.to_thread(_read, file, remaining)
                remaining -= len(data)
                candidate, _ = await asyncio.to_thread(_cached, file, data)
                if str(file_id) not in pins:
                    candidate.reason = "REGISTRATION_REQUIRED"
                elif pins[str(file_id)] != candidate.sha256:
                    candidate.reason = "REGISTERED_BYTES_CHANGED"
                elif str(file_id) in pending:
                    candidate.reason = "UPGRADE_CONFIRMATION_REQUIRED"
                elif not candidate.reason and candidate.sha256 in seen:
                    candidate.reason = "DUPLICATE_NOTICE"
                    informational.append(candidate)
                    continue
                seen.add(candidate.sha256)
            except Oversized:
                candidate.reason = "OVERSIZED"
            except ReviewLimit:
                return over_limit()
            except (OSError, ValueError):
                candidate.reason = "SOURCE_UNAVAILABLE"
        candidates.append(candidate)
    recent = await db.scalars(
        attachments.where(
            ChatFile.id.not_in([scope.workbook_id, *scope.source_ids]),
            ~select(WorkbookHead.workbook_id)
            .where(
                WorkbookHead.conversation_id == room,
                (WorkbookHead.workbook_id == ChatFile.id)
                | (WorkbookHead.current_file_id == ChatFile.id),
            )
            .exists(),
            ChatFile.file_type.in_(("text", "xlsx")),
            (ChatFile.filename.ilike("%.txt") | ChatFile.filename.ilike("%.xlsx")),
        )
        .order_by(ChatFile.id)
        .limit(MAX_NOTICE_FILES - len(scope.source_ids) + 1)
    )
    for index, file in enumerate(recent, start=len(scope.source_ids) + 1):
        if index > MAX_NOTICE_FILES:
            return over_limit()
        try:
            candidate, consumed = await _unregistered(
                file, scope, day, registered_hashes, dismissed_hashes, remaining
            )
            remaining -= consumed
        except Oversized:
            candidate = Candidate(id=file.id, filename=file.filename, reason="OVERSIZED")
        except ReviewLimit:
            return over_limit()
        except (OSError, ValueError):
            continue
        if candidate:
            if candidate.reason == "DISMISSED":
                informational.append(candidate)
            else:
                candidates.append(candidate)
    result = resolve(scope, day, candidates, choices)
    result.candidates.extend(informational)
    return result
