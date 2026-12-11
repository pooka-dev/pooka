"""Opt-in usage counts sent to Google Analytics 4 through the Measurement Protocol.

Nothing leaves the device unless this installation's owner turned usage statistics on and the
build carries a measurement ID and API secret. Only events and values listed here are sent:
never messages, file names, addresses, room titles or account identifiers.
"""

import asyncio
import json
import logging
import os
import re
import time
from contextlib import suppress
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict

from app.core.config import settings

logger = logging.getLogger(__name__)

Consent = Literal["granted", "denied"]
_ENDPOINT = "https://www.google-analytics.com/{debug}mp/collect"
_BATCH = 20
_QUEUE_LIMIT = 200
_FLUSH_SECONDS = 10.0
# GA4 counts a user as active only with some engagement time on an event.
_ENGAGEMENT_MSEC = 100

_PLATFORMS = frozenset({"desktop", "web"})
_EVENTS: dict[str, dict[str, frozenset[str] | type]] = {
    "app_open": {"app_version": str, "platform": _PLATFORMS},
    "page_view": {"page": frozenset()},  # Checked against the page templates below.
    "runner_connected": {"engine": frozenset({"codex", "claude", "agy"})},
    "api_runner_connected": {"provider": frozenset({"anthropic", "openai", "google"})},
    "attachment_added": {"kind": frozenset({"file", "page"})},
    "agent_page_read": {"result": frozenset({"read", "login", "error", "refused", "denied"})},
    "document_approved": {},
    "schedule_created": {
        "kind": frozenset({"web", "reminder", "checklist", "review", "summary", "modify", "other"})
    },
    "extension_added": {
        "kind": frozenset({"skill", "local_connector", "remote_connector", "plugin"}),
        "via": frozenset({"discovered", "single_box", "plugin_import"}),
    },
    "extension_used": {
        "kind": frozenset(
            {"skill", "bundled_tool", "browser", "local_connector", "remote_connector", "artifact"}
        ),
        "engine": frozenset({"claude", "codex", "agy", "anthropic", "openai", "google"}),
    },
    "artifact_exported": {
        "format": frozenset({"md", "html", "mmd", "svg", "docx", "xlsx", "pptx", "txt", "jsx"})
    },
    "permission_level_set": {
        "level": frozenset({"1", "2", "3", "4", "5"}),
        "scope": frozenset({"default", "chat"}),
    },
    "workspace_folder_chosen": {
        "target": frozenset({"chat_default", "chat_custom", "default_root"}),
    },
}
# Added with consent copy version 2: sent only after the owner saw that copy (PD-50, PD-54).
_SCOPE_VERSION = 2
_SCOPE_EVENTS = frozenset(
    {
        "extension_added",
        "extension_used",
        "artifact_exported",
        "permission_level_set",
        "workspace_folder_chosen",
    }
)
# "Was it used" events: the first of each value combination per app run (PD-52, PD-53).
_ONCE_PER_RUN = frozenset(
    {"extension_added", "extension_used", "artifact_exported", "workspace_folder_chosen"}
)
_UUID = r"[0-9a-fA-F-]{36}"
_SETTINGS_PAGES = (
    "runtime",
    "browser",
    "documents",
    "masking",
    "app",
    "account",
    "profile",
    "appearance",
    "notifications",
    "slash-commands",
    "extensions",
)
# Only these app pages are counted, as templates. Any other path is not sent.
_PAGES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), template)
    for pattern, template in (
        (r"/chat/?", "/chat"),
        (rf"/chat/{_UUID}/?", "/chat/:room"),
        (r"/dashboard/?", "/dashboard"),
        (r"/settings/?", "/settings"),
        (rf"/settings/({'|'.join(_SETTINGS_PAGES)})/?", ""),
    )
)


_PAGE_TEMPLATES = frozenset(
    {
        "/chat",
        "/chat/:room",
        "/dashboard",
        "/settings",
        *(f"/settings/{page}" for page in _SETTINGS_PAGES),
    }
)


def _platform() -> str:
    return "desktop" if os.environ.get("AGENT_KIT_SESSION") else "web"


def page_template(path: str) -> str | None:
    """The counted template for an app path, or None. Locale prefixes are dropped."""
    bare = re.sub(r"^/(?:ko|en)(?=/|$)", "", path.split("?", 1)[0].split("#", 1)[0]) or "/"
    for pattern, template in _PAGES:
        if match := pattern.fullmatch(bare):
            return template or "/settings/" + match.group(1)
    return None


class AnalyticsStatus(BaseModel):
    available: bool
    consent: Consent | None
    # True when this installation agreed to the earlier, shorter list and has not yet seen the
    # notice about the added items.
    scope_notice: bool = False


class AnalyticsConsentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    granted: bool


class PageViewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str


def _state_file() -> Path:
    return settings.sqlite_db_path.parent / "analytics.json"


def _read_state() -> dict[str, Any]:
    try:
        state = json.loads(_state_file().read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _write_state(state: dict[str, Any]) -> None:
    target = _state_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f"{target.name}.{uuid4().hex}")
    temp.write_text(json.dumps(state) + "\n", encoding="utf8")
    os.replace(temp, target)


def available() -> bool:
    return bool(settings.ANALYTICS_MEASUREMENT_ID and settings.ANALYTICS_API_SECRET)


def _valid(name: str, params: dict[str, Any]) -> bool:
    schema = _EVENTS.get(name)
    if schema is None or set(params) != set(schema):
        return False
    for key, rule in schema.items():
        value = params[key]
        if name == "page_view":
            if value not in _PAGE_TEMPLATES:
                return False
        elif rule is str:
            if not isinstance(value, str) or not 1 <= len(value) <= 40:
                return False
        elif isinstance(rule, frozenset) and value not in rule:
            return False
    return True


async def _post(url: str, params: dict[str, Any], body: dict[str, Any]) -> str:
    async with httpx.AsyncClient(timeout=5.0) as http:
        response = await http.post(url, params=params, json=body)
    return response.text


class _Sender:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[dict[str, Any]] | None = None
        self.task: asyncio.Task[None] | None = None
        self.session = int(time.time())

    def put(self, event: dict[str, Any]) -> None:
        if self.queue is None:
            self.queue = asyncio.Queue(_QUEUE_LIMIT)
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._run(), name="usage-analytics")
        with suppress(asyncio.QueueFull):
            self.queue.put_nowait(event)

    def drop(self) -> None:
        if self.queue is not None:
            while not self.queue.empty():
                self.queue.get_nowait()

    async def _run(self) -> None:
        assert self.queue is not None
        while True:
            batch = [await self.queue.get()]
            with suppress(TimeoutError):
                async with asyncio.timeout(_FLUSH_SECONDS):
                    while len(batch) < _BATCH:
                        batch.append(await self.queue.get())
            await self._send(batch)

    async def _send(self, events: list[dict[str, Any]]) -> None:
        state = _read_state()
        client = state.get("client_id")
        if state.get("consent") != "granted" or not isinstance(client, str) or not available():
            return
        url = _ENDPOINT.format(debug="debug/" if settings.ANALYTICS_DEBUG else "")
        body = {"client_id": client, "events": events}
        params = {
            "measurement_id": settings.ANALYTICS_MEASUREMENT_ID,
            "api_secret": settings.ANALYTICS_API_SECRET,
        }
        try:
            reply = await _post(url, params, body)
            if settings.ANALYTICS_DEBUG:
                logger.info("Analytics validation: %s", reply[:2000])
        except httpx.HTTPError as exc:
            logger.info("Analytics batch not sent (%s)", type(exc).__name__)

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
        self.task = None


_sender = _Sender()
_sent_once: set[tuple[str, tuple[tuple[str, str], ...]]] = set()


def _scope(state: dict[str, Any]) -> int:
    value = state.get("scope")
    return value if isinstance(value, int) else 1


def track(name: str, **params: Any) -> None:
    """Queue one allowed event when this installation has opted in. Never raises."""
    try:
        if not available():
            return
        state = _read_state()
        if state.get("consent") != "granted":
            return
        if name in _SCOPE_EVENTS and _scope(state) < _SCOPE_VERSION:
            return
        if not _valid(name, params):
            logger.warning("Analytics event refused: %s", name)
            return
        once_key = (name, tuple(sorted((k, str(v)) for k, v in params.items())))
        if name in _ONCE_PER_RUN and once_key in _sent_once:
            return
        _sender.put(
            {
                "name": name,
                "params": {
                    **params,
                    "session_id": _sender.session,
                    "engagement_time_msec": _ENGAGEMENT_MSEC,
                },
            }
        )
        if name in _ONCE_PER_RUN:
            _sent_once.add(once_key)
    except (OSError, RuntimeError):
        return


def app_version() -> str:
    try:
        return metadata.version("pooka")[:40]
    except metadata.PackageNotFoundError:
        return "unknown"


async def start_analytics() -> None:
    track("app_open", app_version=app_version(), platform=_platform())


async def stop_analytics() -> None:
    await _sender.stop()


class AnalyticsService:
    """The installation's usage-statistics choice. It belongs to the device, not to an account."""

    def status(self) -> AnalyticsStatus:
        state = _read_state()
        consent = state.get("consent")
        return AnalyticsStatus(
            available=available(),
            consent=consent if consent in ("granted", "denied") else None,
            scope_notice=available() and consent == "granted" and _scope(state) < _SCOPE_VERSION,
        )

    def set_consent(self, granted: bool) -> AnalyticsStatus:
        state = _read_state()
        if granted:
            state = {
                "consent": "granted",
                "client_id": state.get("client_id") or f"{uuid4().int % 10**10}.{int(time.time())}",
                "decided_at": datetime.now(UTC).isoformat(),
                # Agreeing now means agreeing to the current copy, which lists every event.
                "scope": _SCOPE_VERSION,
            }
        else:
            # A new opt-in later starts with a new identifier; queued events are discarded.
            state = {"consent": "denied", "decided_at": datetime.now(UTC).isoformat()}
            _sender.drop()
            _sent_once.clear()
        _write_state(state)
        if granted:
            track("app_open", app_version=app_version(), platform=_platform())
        return self.status()

    def acknowledge_scope_notice(self) -> AnalyticsStatus:
        """Record that the owner saw the notice about the added items (PD-54)."""
        state = _read_state()
        if state.get("consent") == "granted" and _scope(state) < _SCOPE_VERSION:
            state["scope"] = _SCOPE_VERSION
            _write_state(state)
        return self.status()

    def page_view(self, path: str) -> None:
        if (template := page_template(path)) is not None:
            track("page_view", page=template)
