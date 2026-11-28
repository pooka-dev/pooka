"""Read-only display feed of one app-started CLI chat run (the "session view").

The chat adapter publishes allowed status lines and filtered CLI response text here. Viewers read
by sequence number from a bounded in-memory buffer, so a slow, closed or reconnecting viewer never
applies backpressure to the CLI or the chat stream, and opening or closing a viewer never starts,
stops or saves a run. Nothing in this module is written to disk or logged.
"""

import asyncio
import re
import sys
import time
from collections import OrderedDict, deque
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from app.core.exceptions import NotFoundError
from app.services.pii.rules import detect
from app.services.storage_budget import StorageSettingsUnreadable, policy

Phase = Literal[
    "connecting", "running", "saving", "saved", "save_failed", "failed", "stopping", "stopped"
]
Source = Literal["pooka", "cli"]
CLOSED: frozenset[str] = frozenset({"saved", "save_failed", "failed", "stopped"})

_MAX_EVENTS = 400
_MAX_TEXT = 256 * 1024
_MAX_FEEDS = 32
_RETAIN_SECONDS = 90.0
_HEARTBEAT_SECONDS = 10.0
_MAX_FOLLOW_SECONDS = 600.0
_LINE_SOFT = 400
_LINE_HARD = 2000
_HOLD = 64
_ECHO = 24
_RETRY = 64

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-Z\\-_]?")
# C0/C1 controls other than tab and newline, zero-width and bidirectional formatting characters.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏‪-‮⁠-⁩﻿]")
_CREDENTIAL = re.compile(
    r"\b(?:sk|rk|pk)-(?:[A-Za-z0-9_]+-)*[A-Za-z0-9_]{16,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bxox[abposr]-[A-Za-z0-9-]{10,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bAIza[0-9A-Za-z_-]{30,}"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r"|(?i:bearer)\s+[A-Za-z0-9._~+/-]{16,}=*"
    # NAME=value and name: value pairs whose name mentions a secret, token, password or key.
    r"|(?i:\b[\w.-]{0,40}(?:secret|token|passw(?:or)?d|api[_-]?key|access[_-]?key|private[_-]?key"
    r"|credential)[\w.-]{0,40})\s*[:=]\s*[\"']?[^\s\"']{6,}"
)
_KEY_BEGIN = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_KEY_END = re.compile(r"-----END [A-Z0-9 ]*PRIVATE KEY-----")
SENT_TEXT = "[보낸 내용 생략]"
CREDENTIAL_TEXT = "[인증값 가림]"
TERM_TEXT = "[보호 용어 가림]"
PII_TEXT = "[개인정보 가림]"


class DisplayFilter:
    """Turn raw CLI response chunks into plain display lines.

    Text is held until a line ends or a safe cut exists, so a value split across chunks is checked
    whole. A cut never falls inside a value to mask, and the next part of the same line is checked
    with the tail of the previous part, so a keyword stays next to its number. Each emitted part has
    terminal controls removed, then any 24-character run repeated from the text sent to the CLI,
    credential-shaped values, private keys, the room's protected originals and rule-detected
    personal data replaced by fixed labels. Only the pending line, a short context tail and
    fingerprints of the sent text are kept.
    """

    def __init__(self, sent: Iterable[str] = (), terms: Iterable[str] = ()) -> None:
        self._pending = ""
        self._carry = ""
        self._tried = 0
        self._in_key = False
        self._lead: str | None = None
        self._sent: set[int] = set()
        for text in sent:
            for index in range(len(text) - _ECHO + 1):
                self._sent.add(hash(text[index : index + _ECHO]))
        words = sorted({term for term in terms if len(term.strip()) >= 2}, key=len, reverse=True)
        self._terms = re.compile("|".join(map(re.escape, words))) if words else None

    def _spans(self, text: str) -> list[tuple[int, int, str]]:
        spans: list[tuple[int, int, str]] = []
        if self._sent and len(text) >= _ECHO:
            for index in range(len(text) - _ECHO + 1):
                if hash(text[index : index + _ECHO]) in self._sent:
                    end = index + _ECHO
                    if spans and index <= spans[-1][1]:
                        spans[-1] = (spans[-1][0], end, SENT_TEXT)
                    else:
                        spans.append((index, end, SENT_TEXT))
        for begin in _KEY_BEGIN.finditer(text):
            finish = _KEY_END.search(text, begin.end())
            spans.append((begin.start(), finish.end() if finish else len(text), CREDENTIAL_TEXT))
        spans += [(m.start(), m.end(), CREDENTIAL_TEXT) for m in _CREDENTIAL.finditer(text)]
        if self._terms is not None:
            spans += [(m.start(), m.end(), TERM_TEXT) for m in self._terms.finditer(text)]
        spans += [(m.start, m.end, PII_TEXT) for m in detect(text)]
        merged: list[tuple[int, int, str]] = []
        for start, end, label in sorted(spans):
            if merged and start < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]), merged[-1][2])
            else:
                merged.append((start, end, label))
        return merged

    def _context_spans(self, text: str) -> list[tuple[int, int, str]]:
        """Spans of `text`, found with the already-shown tail of the same line before it."""
        shift = len(self._carry)
        return [
            (max(start - shift, 0), end - shift, label)
            for start, end, label in self._spans(self._carry + text)
            if end > shift
        ]

    def _emit(self, raw: str, *, line_end: bool, hard: bool = False) -> str | None:
        text = _CONTROL.sub("", _ANSI.sub("", raw))
        if self._in_key:
            finish = _KEY_END.search(text)
            if finish is None:
                return None
            self._in_key, self._carry = False, ""
            text = text[finish.end() :]
        spans = self._context_spans(text)
        self._carry = "" if line_end else (self._carry + text)[-_HOLD:]
        if self._lead is not None:
            # The previous part ended inside a masked value: its continuation stays masked.
            run = re.match(r"\S+", text)
            if run:
                spans.append((0, run.end(), self._lead))
            if not run or run.end() < len(text) or line_end:
                self._lead = None
        begins = list(_KEY_BEGIN.finditer(text))
        if begins and not _KEY_END.search(text, begins[-1].end()):
            self._in_key = True
        elif hard and not line_end:
            self._lead = next((label for _, end, label in spans if end >= len(text)), self._lead)
        parts, cursor = [], 0
        for start, end, label in sorted(spans):
            if end <= cursor:
                continue
            if start >= cursor:
                parts += [text[cursor:start], label]
            cursor = end
        parts.append(text[cursor:])
        shown = "".join(parts).rstrip()
        return shown if shown.strip() else None

    def _cut(self, text: str, hold: int) -> tuple[int, bool]:
        """Where to split `text`: the last whitespace outside masked values, else a hard cut."""
        limit = min(len(text) - hold, _LINE_HARD)
        hard = len(text) > _LINE_HARD
        if limit <= 0 or (not hard and not re.search(r"[ \t]", text[:limit])):
            return 0, False
        spans = self._context_spans(text)
        cut = limit
        while (cut := max(text.rfind(" ", 0, cut), text.rfind("\t", 0, cut))) > 0:
            if not any(start < cut < end for start, end, _ in spans):
                return cut, False
        if not hard:
            return 0, False
        cut = limit
        for start, end, _ in spans:
            if start < cut < end:
                cut = start if start > 0 else min(end, len(text))
        return cut, True

    def _split(self, *, complete: bool) -> list[str]:
        out: list[str] = []
        while len(self._pending) > (_LINE_HARD if complete else _LINE_SOFT):
            text = self._pending
            if not complete and len(text) <= _LINE_HARD and len(text) - self._tried < _RETRY:
                break
            cut, hard = self._cut(text, 0 if complete else _HOLD)
            if not cut:
                self._tried = len(text)
                break
            self._tried = 0
            self._pending = text[cut:].lstrip(" \t") if not hard else text[cut:]
            if (line := self._emit(text[:cut], line_end=False, hard=hard)) is not None:
                out.append(line)
        return out

    def feed(self, chunk: str) -> list[str]:
        text = (self._pending + chunk).replace("\r\n", "\n").replace("\r", "\n")
        *lines, rest = text.split("\n")
        out: list[str] = []
        for line in lines:
            self._pending = line
            out += self._split(complete=True)
            if (shown := self._emit(self._pending, line_end=True)) is not None:
                out.append(shown)
            self._tried = 0
        self._pending = rest
        return out + self._split(complete=False)

    def finish(self) -> list[str]:
        out = self._split(complete=True)
        shown = self._emit(self._pending, line_end=True)
        self._pending, self._tried = "", 0
        return out + ([] if shown is None else [shown])


@dataclass(frozen=True)
class DisplayEvent:
    seq: int
    at: str
    source: Source
    text: str
    phase: Phase
    failure: tuple[str, bool] | None = None

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": "event",
            "seq": self.seq,
            "at": self.at,
            "source": self.source,
            "text": self.text,
            "phase": self.phase,
        }
        if self.failure is not None:
            reason, possibly_sent = self.failure
            payload["failure"] = {"reason": reason, "possibly_sent": possibly_sent}
        return payload

    @property
    def retained_bytes(self) -> int:
        failure_size = (
            sum(map(sys.getsizeof, self.failure)) + sys.getsizeof(self.failure)
            if self.failure
            else 0
        )
        return sys.getsizeof(self.text) + sys.getsizeof(self.at) + 160 + failure_size


class CliRunFeed:
    """One attempt's display events. Publishing never awaits; closed feeds ignore late input."""

    def __init__(
        self,
        room: UUID,
        owner: UUID | None,
        engine: str,
        sent: Iterable[str] = (),
        terms: Iterable[str] = (),
    ) -> None:
        self.id = uuid4()
        self.room = room
        self.owner = owner
        self.engine = engine
        self.phase: Phase = "connecting"
        self.sent = False
        self.closed_at: float | None = None
        self.revoked = False
        self._stop_note = "로컬 실행 종료 확인 · 중단됨"
        self._events: deque[DisplayEvent] = deque()
        self._size = 0
        self._seq = 0
        self._receiving = False
        self._wake = asyncio.Event()
        self._filter = DisplayFilter(sent, terms)

    @property
    def closed(self) -> bool:
        return self.closed_at is not None

    @property
    def last(self) -> int:
        return self._seq

    @property
    def first(self) -> int:
        return self._events[0].seq if self._events else self._seq + 1

    def _push(self, source: Source, text: str, failure: tuple[str, bool] | None = None) -> None:
        self._seq += 1
        event = DisplayEvent(
            self._seq,
            datetime.now(UTC).isoformat(timespec="seconds"),
            source,
            text,
            self.phase,
            failure,
        )
        self._events.append(event)
        self._size += event.retained_bytes
        while len(self._events) > _MAX_EVENTS or self._size > _MAX_TEXT:
            self._discard_first()
        if self.id in _FEEDS:
            _compact()
        self._wake.set()
        self._wake = asyncio.Event()

    def _discard_first(self) -> None:
        self._size -= self._events.popleft().retained_bytes

    def _discard_output(self) -> None:
        self._events.clear()
        self._size = 0

    def _status(self, phase: Phase, text: str, failure: tuple[str, bool] | None = None) -> None:
        if self.closed:
            return
        self.phase = phase
        self._push("pooka", text, failure)

    def signal(self, name: str) -> None:
        """Adapter signals: `sent` before the input is written, `ready` once model/turn match."""
        if self.closed or self.phase not in {"connecting", "running"}:
            return
        if name == "sent":
            self.sent = True
        elif name == "ready" and self.phase == "connecting":
            self._status("running", "실행기 연결 확인")

    def output(self, chunk: str) -> None:
        if self.closed or self.phase not in {"connecting", "running"}:
            return
        if self.phase == "connecting":
            self._status("running", "실행기 연결 확인")
        if not self._receiving:
            self._receiving = True
            self._status("running", "CLI 응답 수신 시작")
        for line in self._filter.feed(chunk):
            self._push("cli", line)

    def completed(self) -> None:
        if self.closed or self.phase not in {"connecting", "running"}:
            return
        for line in self._filter.finish():
            self._push("cli", line)
        self._status("saving", "CLI 응답 완료 · 답변 저장 중")

    def stopping(self, note: str | None = None) -> None:
        """The chat stream closed. `note` is the closing text once the child is released."""
        if note:
            self._stop_note = note
        if not self.closed and self.phase != "stopping":
            self._status("stopping", "중지 요청 중")

    def close(self, phase: Phase, text: str, *, failure: tuple[str, bool] | None = None) -> None:
        if self.closed:
            return
        self._status(phase, text, failure)
        self.closed_at = time.monotonic()
        self._filter = DisplayFilter()  # drop the sent-text fingerprints with the run
        _compact()
        with suppress(RuntimeError):  # no running loop: the next lookup prunes instead
            asyncio.get_running_loop().call_later(_RETAIN_SECONDS + 1, _prune)

    def revoke(self) -> None:
        """Room deleted or access lost: drop the buffer and end every viewer without output."""
        self.revoked = True
        self.closed_at = self.closed_at or time.monotonic()
        self._discard_output()
        self._wake.set()

    def fail(self, reason: str) -> None:
        if self.phase == "saving":
            self.close("save_failed", "CLI 응답 완료 · 답변을 저장하지 못했습니다")
            return
        sent = (
            "입력이 CLI에 전달됐을 수 있습니다."
            if self.sent
            else "CLI에 입력을 보내기 전에 중단했습니다."
        )
        self.close("failed", f"실행 실패 · {reason} {sent}", failure=(reason, self.sent))

    def settle(self) -> None:
        """Called after the child process has been released."""
        if self.closed:
            return
        if self.phase == "stopping":
            self.close("stopped", self._stop_note)
        else:
            self.fail("실행 연결이 종료됐습니다.")

    def hello(self) -> dict[str, Any]:
        return {
            "type": "hello",
            "run": str(self.id),
            "engine": self.engine,
            "phase": self.phase,
            "first": self.first,
            "last": self.last,
            "sent": self.sent,
        }

    async def follow(
        self, after: int = 0, alive: Callable[[], Awaitable[bool]] | None = None
    ) -> AsyncGenerator[dict[str, Any]]:
        """Events after `after`, then live ones. A skipped range is reported once as a gap."""
        yield self.hello()
        cursor = min(max(after, 0), self._seq)
        deadline = time.monotonic() + _MAX_FOLLOW_SECONDS
        check_at = time.monotonic() + _HEARTBEAT_SECONDS
        while True:
            if time.monotonic() >= check_at:
                check_at = time.monotonic() + _HEARTBEAT_SECONDS
                if alive is not None and not await alive():
                    yield {"type": "end", "phase": self.phase, "reason": "revoked"}
                    return
                if time.monotonic() > deadline:
                    yield {"type": "end", "phase": self.phase, "reason": "expired"}
                    return
            if self.revoked:
                yield {"type": "end", "phase": self.phase, "reason": "revoked"}
                return
            wake = self._wake
            first = self.first
            if cursor + 1 < first:
                yield {"type": "gap", "from": cursor + 1, "to": first - 1}
                cursor = first - 1
            batch = [event for event in self._events if event.seq > cursor]
            for event in batch:
                if self.revoked:
                    break
                yield event.as_dict()
                cursor = event.seq
            if self.revoked:
                continue
            if self.closed and cursor >= self._seq:
                yield {"type": "end", "phase": self.phase}
                return
            if batch:
                continue
            try:
                await asyncio.wait_for(wake.wait(), max(check_at - time.monotonic(), 0.01))
            except TimeoutError:
                yield {"type": "ping"}


_FEEDS: OrderedDict[UUID, CliRunFeed] = OrderedDict()
_memory_limit = 8 * 1024**2
_warning_percent = 80
_evicted_feeds = 0
_trimmed_events = 0


def _discard_closed(key: UUID) -> None:
    global _evicted_feeds
    _FEEDS.pop(key)._discard_output()
    _evicted_feeds += 1


def _prune() -> None:
    now = time.monotonic()
    for key, feed in list(_FEEDS.items()):
        if feed.closed_at is not None and now - feed.closed_at > _RETAIN_SECONDS:
            _discard_closed(key)


def _compact() -> None:
    global _trimmed_events
    used = sum(feed._size for feed in _FEEDS.values())
    target = _memory_limit * _warning_percent // 100
    if used >= target or len(_FEEDS) > _MAX_FEEDS:
        completed = sorted(
            (feed for feed in _FEEDS.values() if feed.closed),
            key=lambda feed: feed.closed_at or 0,
        )
        for feed in completed:
            if used < target and len(_FEEDS) <= _MAX_FEEDS:
                break
            used -= feed._size
            _discard_closed(feed.id)
    while used > _memory_limit:
        oldest = min(
            (feed for feed in _FEEDS.values() if feed._events),
            key=lambda feed: feed._events[0].at,
        )
        before = oldest._size
        oldest._discard_first()
        used -= before - oldest._size
        _trimmed_events += 1


def configure_memory(config: dict[str, int]) -> dict[str, int]:
    global _memory_limit, _warning_percent
    _memory_limit = config["memory_limit_bytes"]
    _warning_percent = config["warning_percent"]
    _prune()
    _compact()
    return {
        "memory_used_bytes": sum(feed._size for feed in _FEEDS.values()),
        "memory_evicted_feeds": _evicted_feeds,
        "memory_trimmed_events": _trimmed_events,
    }


def open_feed(
    room: UUID,
    owner: UUID | None,
    engine: str,
    sent: Iterable[str] = (),
    terms: Iterable[str] = (),
) -> CliRunFeed:
    with suppress(StorageSettingsUnreadable):
        configure_memory(policy())
    feed = CliRunFeed(room, owner, engine, sent, terms)
    _FEEDS[feed.id] = feed
    _compact()
    return feed


def run_feed(room: UUID, run: UUID, owner: UUID) -> CliRunFeed:
    """The feed of an attempt the server issued for this owner's room, else not found."""
    _prune()
    feed = _FEEDS.get(run)
    if feed is None or feed.room != room or feed.owner != owner:
        raise NotFoundError(message="이 실행의 출력을 찾을 수 없습니다.", details={"run": str(run)})
    return feed


def forget_room(room: UUID) -> None:
    """Drop every feed of a deleted room so no viewer can read its remaining output."""
    for key, feed in list(_FEEDS.items()):
        if feed.room == room:
            feed.revoke()
            del _FEEDS[key]


# The chat adapter sets this per run; CLI runners call `signal()` without changing their output.
_SIGNAL: ContextVar[Callable[[str], None] | None] = ContextVar("cli_run_signal", default=None)


def bind_signal(feed: CliRunFeed) -> None:
    _SIGNAL.set(feed.signal)


def run_signal(name: str) -> None:
    if (handler := _SIGNAL.get()) is not None:
        handler(name)
