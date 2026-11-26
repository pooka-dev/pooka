"""Synthetic dependencies for the web stage runners in :mod:`evals.stages`.

Product code does the work: the monitor service seeds, claims, compares and publishes; the summary
module prepares, sends and restores. This module only stands in for what CI does not have:

- :func:`fixed_capture` is the fixed capture adapter of the 025 ``/web/compare`` stage. It reads
  one element by tag name from the fixture HTML, so comparison is judged without a browser. The
  browser path itself is judged by the ``web/capture`` runner through the Playwright shim.
- :func:`transmitter` is the virtual model endpoint. It answers below the HTTP client, so the
  request has been fully serialized by the product before it is captured.
- :func:`profile` is a disposable desktop profile: a temporary SQLite file, media folder and user.
  Rooms are created per case label, and scopes are reported back in those labels.
"""

import json
import re
import tempfile
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.db.models  # noqa: F401 - registers every table for create_all
from app.core.config import settings
from app.db.base import Base
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.db.models.user import User
from app.db.session import create_sqlite_engine
from app.schemas.monitor import MonitorEdit, MonitorInput
from app.services.monitoring import consent, scope, service
from app.services.monitoring.browser import Capture
from app.services.protected_runtime import engines

_PLACEHOLDER = re.compile(r"\$\{[A-Z_]+\}")


class _Selection(HTMLParser):
    def __init__(self, tag: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tag, self.depth = tag, 0
        self.parts: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == self.tag:
            if self.depth == 0:
                self.parts.append([])
            self.depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == self.tag and self.depth:
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.depth:
            self.parts[-1].append(data)


def fixed_capture(html: str, selector: str) -> Capture:
    """Text of the single element named by a tag selector, with the browser adapter's limits."""
    if not re.fullmatch(r"[a-z][a-z0-9]*", selector):
        raise ValueError("the fixed capture adapter reads tag selectors only")
    parser = _Selection(selector)
    parser.feed(html)
    parser.close()
    if len(parser.parts) != 1:
        return Capture("INCOMPLETE")
    text = "".join(parser.parts[0]).strip()
    return Capture("COLLECTED", text) if 0 < len(text) <= 32000 else Capture("INCOMPLETE")


@contextmanager
def transmitter(reply: Callable[[dict[str, Any]], str]) -> Generator[list[httpx.Request]]:
    """Answer every outbound request with a chat completion; keep the serialized requests."""
    sent: list[httpx.Request] = []

    async def handle(_transport: httpx.AsyncHTTPTransport, request: httpx.Request) -> Any:
        await request.aread()
        sent.append(request)
        content = reply(json.loads(request.content))
        message = {"role": "assistant", "content": content}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", handle):
        yield sent


def _common_prefix(left: str, right: str) -> int:
    size = 0
    while size < min(len(left), len(right)) and left[size] == right[size]:
        size += 1
    return size


def placeholders(plain: str, masked: str, binding: dict[str, dict[str, str]]) -> dict[str, str]:
    """Map each case placeholder to the token the product wrote in place of its original value.

    The plain and pseudonymized diffs are aligned line by line; the differing middle of a changed
    line is one replaced value. The token format is whatever the product vault mints.
    """
    found: dict[str, str] = {}
    plain_lines, masked_lines = plain.splitlines(), masked.splitlines()
    if len(plain_lines) != len(masked_lines):
        raise ValueError("pseudonymization changed the line structure of the diff")
    for before, after in zip(plain_lines, masked_lines, strict=True):
        if before == after:
            continue
        start = _common_prefix(before, after)
        end = _common_prefix(before[start:][::-1], after[start:][::-1])
        original, token = before[start : len(before) - end], after[start : len(after) - end]
        for name, item in binding.items():
            if item["original"] == original:
                found[name] = token
    return found


def fill(template: str, tokens: dict[str, str]) -> str:
    for name, token in tokens.items():
        template = template.replace(name, token)
    if _PLACEHOLDER.search(template):
        raise ValueError("model reply placeholder without a token")
    return template


def changed_lines(diff: str, tokens: dict[str, str]) -> list[str]:
    """Unified diff lines without file and hunk headers, with tokens shown as placeholders."""
    lines = diff.splitlines()
    if len(lines) >= 2 and lines[0].startswith("--- ") and lines[1].startswith("+++ "):
        lines = lines[2:]
    lines = [line for line in lines if not line.startswith("@@ ")]
    for name, token in tokens.items():
        lines = [line.replace(token, name) for line in lines]
    return lines


@dataclass
class State:
    files: int
    messages: int
    baseline_id: UUID | None
    baseline_text: str | None
    baseline_scope: dict[str, Any] | None
    run_status: str
    run_summary: str


class Profile:
    """One disposable profile with a user, rooms by label and the monitor rule under test."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], user_id: UUID) -> None:
        self.factory, self.user_id = sessions, user_id
        self.rooms: dict[str, UUID] = {}

    def sessions(self) -> Any:
        return self.factory.begin()

    async def _room(self, db: AsyncSession, label: str) -> UUID:
        if label not in self.rooms:
            room = Conversation(user_id=self.user_id, title=label)
            db.add(room)
            await db.flush()
            self.rooms[label] = room.id
        return self.rooms[label]

    async def _rule(self, db: AsyncSession, where: dict[str, Any]) -> MonitorRule:
        body = MonitorInput(
            name="corpus",
            url=where["url"],
            selector=where["selector"],
            account=where["account"],
            response_scope=where.get("response_scope"),
        )
        return await service.create(db, await self._room(db, where["room"]), body)

    async def _publish(self, db: AsyncSession, rule: MonitorRule, text: str) -> None:
        await service.act(db, rule, "run")
        job = await service.claim_job(db, datetime.now(UTC))
        if job is None:
            raise RuntimeError("the seeded run was not claimed")
        await service.publish(db, job[0], Capture("COLLECTED", text))
        await db.flush()

    async def seed(
        self,
        current: dict[str, Any],
        prior: tuple[dict[str, Any], str] | None,
        *,
        engine: str,
        allow_external: bool,
        scope_event: str | None,
    ) -> UUID:
        """Create the rule, publish the prior snapshot under its scope, then move to ``current``.

        A confirmed account change goes through the product edit. Any other difference between
        the prior and current scope is injected state: the product must refuse to compare it.
        """
        async with self.sessions() as db:
            if prior is None:
                rule = await self._rule(db, current)
            else:
                prior_scope, prior_text = prior
                rule = await self._rule(db, prior_scope)
                await self._publish(db, rule, prior_text)
                if prior_scope["room"] != current["room"]:
                    stored = rule
                    rule = await self._rule(db, prior_scope | {"room": current["room"]})
                    rule.baseline_id, rule.baseline_scope = (
                        stored.baseline_id,
                        stored.baseline_scope,
                    )
            if scope_event == "confirmed_account_changed":
                rule = await service.edit(db, rule, MonitorEdit(account=current["account"]))
            elif scope_event is not None:
                raise ValueError("unknown scope event")
            for name in ("url", "selector", "account", "response_scope"):
                setattr(rule, name, current.get(name))
            rule.summary_engine, rule.allow_external = engine, allow_external
            if allow_external:
                consent.grant(rule)
            await db.flush()
            return rule.id

    async def claim(self, rule_id: UUID) -> service.Job:
        async with self.sessions() as db:
            rule = await db.get(MonitorRule, rule_id)
            assert rule is not None
            await service.act(db, rule, "run")
            job = await service.claim_job(db, datetime.now(UTC))
        if job is None or job[0] != rule.active_id:
            raise RuntimeError("the run under test was not claimed")
        return job

    def labelled(self, where: dict[str, Any] | None) -> dict[str, Any] | None:
        if where is None:
            return None
        names = {str(room): label for label, room in self.rooms.items()}
        return where | {"room": names.get(where["room"], where["room"])}

    async def state(self, rule_id: UUID, run_id: UUID) -> State:
        async with self.sessions() as db:
            rule = await db.get(MonitorRule, rule_id)
            run = await db.get(MonitorRun, run_id)
            assert rule is not None and run is not None
            baseline = await db.get(ChatFile, rule.baseline_id) if rule.baseline_id else None
            return State(
                files=await db.scalar(select(func.count()).select_from(ChatFile)) or 0,
                messages=await db.scalar(select(func.count()).select_from(Message)) or 0,
                baseline_id=rule.baseline_id,
                baseline_text=baseline.parsed_content if baseline else None,
                baseline_scope=self.labelled(scope.of_baseline(rule)),
                run_status=run.status,
                run_summary=run.summary,
            )


def effects(before: State, after: State, model_calls: int) -> dict[str, int]:
    """Increments caused by the operation under test, read back from SQLite."""
    return {
        "model_calls": model_calls,
        "snapshots_created": after.files - before.files,
        "messages_created": after.messages - before.messages,
        "baseline_updates": int(after.baseline_id != before.baseline_id),
    }


@asynccontextmanager
async def profile() -> AsyncGenerator[Profile]:
    """A fresh profile: no installed NER bundle, so the rules-only gate applies as shipped."""
    with (
        tempfile.TemporaryDirectory(prefix="pooka-eval-web-") as scratch,
        patch.object(settings, "MEDIA_DIR", Path(scratch)),
        patch.object(settings, "DOCUMENT_NER_MANIFEST", None),
        patch.object(settings, "DOCUMENT_NER_MANIFEST_SHA256", ""),
        patch.object(engines, "managed_model_ready", return_value=True),
        patch.object(engines.settings, "OPENAI_API_KEY", "eval-synthetic"),
    ):
        database = URL.create("sqlite+aiosqlite", database=str(Path(scratch) / "eval.sqlite3"))
        engine = create_sqlite_engine(database)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory.begin() as db:
                user = User(email="eval@example.test")
                db.add(user)
                await db.flush()
            yield Profile(factory, user.id)
        finally:
            await engine.dispose()
