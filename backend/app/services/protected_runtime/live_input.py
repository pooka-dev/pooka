"""Authenticated continuation of a live Claude run, and page approvals for every CLI runner.

Both go through the run's RAM vault.
"""

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.core.exceptions import BadRequestError, NotFoundError
from app.schemas.monitor import MonitorBrowser
from app.services.analytics import track
from app.services.protected_runtime.input_plan import (
    CLI_TEXT_LIMIT,
    FULL_DRAFT_LIMIT,
    CliInputPlanRead,
    CliInputSelection,
    draft_parts,
    remember_input_plan,
    take_input_plan,
)
from app.services.protected_runtime.ner import ner_spans, worker_cold
from app.services.protected_runtime.preview import revoke_previews
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError
from app.services.tool_gateway.types import ToolApprovalPrompt, ToolApprovalResponse
from pipeline.runtime import (
    AgyPageChannel,
    ClaudeContinuation,
    CodexPageChannel,
    LocalCliError,
    PageRequest,
)


class FollowupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt: UUID
    text: StrictStr = Field(min_length=1, max_length=CLI_TEXT_LIMIT)
    selection: CliInputSelection | None = None
    allow_schedule_text: bool = False


class FollowupPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: StrictStr = Field(min_length=CLI_TEXT_LIMIT + 1, max_length=FULL_DRAFT_LIMIT)
    allow_schedule_text: bool = False


class FollowupReceipt(BaseModel):
    queued: bool
    preview: str
    available: bool | None = Field(default=None, exclude_if=lambda value: value is None)


class AnswerChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    choice: int = Field(ge=0, le=5)


class AnswerText(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=2_000)


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: StrictStr = Field(min_length=1, max_length=100)
    answers: list[AnswerChoice | AnswerText] = Field(min_length=1, max_length=4)


class PageDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request: str = Field(min_length=1, max_length=100)
    allow: bool
    # One read only; the setting's browser stays the default.
    browser: MonitorBrowser | None = None


class PageDecisionReceipt(BaseModel):
    decided: bool


class PageLogin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request: str = Field(min_length=1, max_length=100)
    # True: the user finished signing in, read again. False: continue without the page.
    retry: bool


class ToolDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request: str = Field(min_length=1, max_length=100)
    allow: bool
    trust_connector: bool = False
    stop: bool = False
    reason: str = Field(default="", max_length=300)


class ToolDecisionReceipt(BaseModel):
    decided: bool


# Page text can be long; the masking check gets more time than typed input but still ends.
_PAGE_MASK_SECONDS = 10.0


PageMode = Literal["claude", "codex", "agy", "api"]


class LiveInput:
    def __init__(
        self,
        vault: DocumentVault,
        scope: str,
        mode: PageMode = "claude",
        *,
        include_page_tool: bool = True,
        extra_tools: list[dict[str, Any]] | None = None,
    ) -> None:
        self.vault = vault
        self.scope = scope
        self.generation = 0
        self.channel: ClaudeContinuation | CodexPageChannel | AgyPageChannel | None = (
            ClaudeContinuation(page_tool=include_page_tool, extra_tools=extra_tools)
            if mode == "claude"
            else AgyPageChannel(include_page_tool=include_page_tool, extra_tools=extra_tools)
            if mode == "agy"
            else CodexPageChannel(include_page_tool=include_page_tool, extra_tools=extra_tools)
            if mode == "codex"
            else None
        )
        self.page_browsers: dict[str, MonitorBrowser] = {}
        self._logins: dict[str, asyncio.Future[bool]] = {}
        self._tool_approvals: dict[str, asyncio.Future[ToolApprovalResponse]] = {}
        self._tool_timers: dict[str, asyncio.Task[None]] = {}
        self.lock = asyncio.Lock()
        self._page_timer: asyncio.Task[None] | None = None
        self._closed_pages: list[str] = []
        # Loop time of the last page decision, so the run limit pauses only for the actual wait.
        self.page_decided_at: float | None = None
        self.sent: dict[UUID, tuple[str, str]] = {}
        self.history: list[str] = []

    async def locate(self, text: str) -> list[tuple[int, int, str]]:
        try:
            text.encode()
            budget = 20.0 if worker_cold() else 1.5
            return await asyncio.wait_for(asyncio.to_thread(ner_spans, text), timeout=budget)
        except (TimeoutError, UnicodeEncodeError) as exc:
            raise ProtectionError(message="입력의 개인정보 검사를 완료하지 못했습니다.") from exc

    async def mask(self, text: str) -> str:
        spans = await self.locate(text)
        # Only the event loop reads or mutates the live vault, including response restoration.
        return self.vault.mask(text, entities=spans, include_known=True)

    async def mask_page(self, text: str) -> str:
        try:
            text.encode()
            budget = max(_PAGE_MASK_SECONDS, 20.0) if worker_cold() else _PAGE_MASK_SECONDS
            spans = await asyncio.wait_for(asyncio.to_thread(ner_spans, text), timeout=budget)
        except (TimeoutError, UnicodeEncodeError) as exc:
            raise ProtectionError(message="페이지의 개인정보 검사를 완료하지 못했습니다.") from exc
        return self.vault.mask(text, entities=spans, include_known=True)

    def open_page(self, request: PageRequest, seconds: float) -> None:
        """Wait for the user's decision; no answer in time is a refusal."""
        self.close_page()

        async def expire() -> None:
            await asyncio.sleep(seconds)
            async with self.lock:
                if self.channel is not None and self.channel.page_request is request:
                    with suppress(LocalCliError):
                        await self.channel.decide(
                            request, False, "사용자가 시간 안에 응답하지 않아 읽지 않았습니다."
                        )
                    self.page_decided_at = asyncio.get_running_loop().time()
                    self._closed_pages.append(request.identifier)
                    track("agent_page_read", result="denied")

        self._page_timer = asyncio.create_task(expire())

    def take_closed_pages(self) -> list[str]:
        """Requests the timer refused, for the stream to close their cards."""
        closed, self._closed_pages = self._closed_pages, []
        return closed

    def close_page(self) -> None:
        if self._page_timer is not None:
            self._page_timer.cancel()
            self._page_timer = None

    async def decide_page(self, body: PageDecision) -> PageDecisionReceipt:
        async with self.lock:
            if self.channel is None:
                raise BadRequestError(message="이미 끝난 페이지 읽기 요청입니다.")
            request = self.channel.page_request
            if request is None or request.identifier != body.request:
                raise BadRequestError(message="이미 끝난 페이지 읽기 요청입니다.")
            self.close_page()
            if body.allow and body.browser is not None:
                self.page_browsers[request.identifier] = body.browser
            try:
                await self.channel.decide(request, body.allow)
            except LocalCliError as exc:
                raise BadRequestError(message=str(exc)) from exc
            self.page_decided_at = asyncio.get_running_loop().time()
            if not body.allow:
                track("agent_page_read", result="denied")
            return PageDecisionReceipt(decided=True)

    def open_tool_approval(
        self,
        prompt: ToolApprovalPrompt,
        on_timeout: Callable[[str], None] | None = None,
    ) -> asyncio.Future[ToolApprovalResponse]:
        """Register a pending ToolGateway approval card with an expiry timer."""
        loop = asyncio.get_running_loop()
        future: asyncio.Future[ToolApprovalResponse] = loop.create_future()
        self._tool_approvals[prompt.request_id] = future

        async def _expire() -> None:
            await asyncio.sleep(prompt.seconds)
            pending = self._tool_approvals.pop(prompt.request_id, None)
            self._tool_timers.pop(prompt.request_id, None)
            if pending is not None and not pending.done():
                pending.set_result(ToolApprovalResponse(allow=False, timed_out=True))
                if on_timeout is not None:
                    on_timeout(prompt.request_id)

        self._tool_timers[prompt.request_id] = asyncio.create_task(_expire())
        return future

    def decide_tool(self, body: ToolDecision) -> ToolDecisionReceipt:
        """Resolve an active ToolGateway approval prompt from the user's UI action."""
        future = self._tool_approvals.pop(body.request, None)
        timer = self._tool_timers.pop(body.request, None)
        if timer is not None:
            timer.cancel()
        if future is None or future.done():
            raise BadRequestError(message="이미 끝난 도구 승인 요청입니다.")
        # Rule 3 from spec review: clicking "이 연결 신뢰" immediately approves this call too.
        effective_allow = True if body.trust_connector and not body.stop else body.allow
        future.set_result(
            ToolApprovalResponse(
                allow=effective_allow and not body.stop,
                reason=body.reason,
                trust_connector=body.trust_connector and not body.stop,
                stopped=body.stop,
            )
        )
        return ToolDecisionReceipt(decided=True)

    def cancel_tool_approvals(self) -> None:
        for timer in self._tool_timers.values():
            timer.cancel()
        self._tool_timers.clear()
        for future in self._tool_approvals.values():
            if not future.done():
                future.set_result(ToolApprovalResponse(allow=False, stopped=True))
        self._tool_approvals.clear()

    def expect_login(self, identifier: str) -> None:
        """Opened before the card is shown, so an immediate answer is not lost."""
        self._logins[identifier] = asyncio.get_running_loop().create_future()

    async def wait_login(self, identifier: str, seconds: float) -> bool:
        """Whether the user signed in and wants the page read again; no answer in time is no."""
        future = self._logins.get(identifier)
        if future is None:
            return False
        try:
            return await asyncio.wait_for(future, seconds)
        except TimeoutError:
            return False
        finally:
            self._logins.pop(identifier, None)

    def resolve_login(self, body: PageLogin) -> PageDecisionReceipt:
        future = self._logins.get(body.request)
        if future is None or future.done():
            raise BadRequestError(message="이미 끝난 로그인 대기입니다.")
        future.set_result(body.retry)
        return PageDecisionReceipt(decided=True)

    async def mask_label(self, label: str) -> str:
        """Preserve exact run tokens in a provider choice and inspect the remaining text."""
        from pipeline.privacy import TOKEN

        cursor = 0
        parts = []
        for match in TOKEN.finditer(label):
            parts.extend((await self.mask(label[cursor : match.start()]), match[0]))
            cursor = match.end()
        parts.append(await self.mask(label[cursor:]))
        return "".join(parts)

    def binding(self) -> bytes:
        return self.generation.to_bytes(8, "big")

    def advance(self) -> None:
        self.generation += 1
        revoke_previews(self.scope)

    def _claude(self) -> ClaudeContinuation:
        if not isinstance(self.channel, ClaudeContinuation):
            raise BadRequestError(
                message="이 실행은 추가 입력을 받지 않습니다.",
                code="CLI_FOLLOWUP_NOT_ACCEPTED",
                details={"available": False},
            )
        return self.channel

    async def plan(self, body: FollowupPlanRequest) -> CliInputPlanRead:
        channel = self._claude()
        async with self.lock:
            if not channel.available:
                raise BadRequestError(message="실행 연결 또는 추가 입력 한도를 확인하세요.")
            entities = await self.locate(body.text)
            if not channel.available:
                raise BadRequestError(message="이 실행은 이미 끝났습니다.")
            branch = self.vault.fork()
            try:
                parts = draft_parts(branch, body.text, [], entities=entities, include_known=True)
                return remember_input_plan(
                    self.scope, self.binding(), branch, body.text, parts, "claude"
                )
            except BaseException:
                branch.close()
                raise

    async def append(self, body: FollowupInput) -> FollowupReceipt:
        channel = self._claude()
        async with self.lock:
            if replay := self.sent.get(body.attempt):
                if replay[0] != body.text:
                    raise BadRequestError(message="이미 전송을 요청한 입력입니다.")
                return FollowupReceipt(
                    queued=True, preview=replay[1], available=channel.has_capacity
                )
            if not channel.available:
                raise BadRequestError(
                    message="실행 연결 또는 추가 입력 한도를 확인하세요.",
                    code="CLI_FOLLOWUP_NOT_ACCEPTED",
                    details={"available": channel.has_capacity},
                )
            if not body.text.strip():
                raise BadRequestError(message="추가 입력을 작성하세요.")
            if body.selection is None:
                masked = await self.mask(body.text)
            else:
                branch, masked = take_input_plan(
                    self.scope, self.binding(), body.selection, body.text
                )
                with branch:
                    self.vault.merge_selected(branch, masked)
            try:
                await channel.append(masked)
            except LocalCliError as exc:
                raise BadRequestError(message=str(exc)) from exc
            self.sent[body.attempt] = (body.text, masked)
            self.history.append(body.text)
            self.advance()
            return FollowupReceipt(queued=True, preview=masked, available=channel.has_capacity)

    async def answer(self, body: AnswerInput) -> FollowupReceipt:
        channel = self._claude()
        async with self.lock:
            question = channel.question
            if (
                question is None
                or question.identifier != body.question
                or len(question.items) != len(body.answers)
            ):
                raise BadRequestError(message="현재 실행의 질문과 답변을 확인하세요.")
            masked, originals = [], []
            for item, reply in zip(question.items, body.answers, strict=True):
                if isinstance(reply, AnswerChoice):
                    if reply.choice >= len(item["options"]):
                        raise BadRequestError(message="현재 질문의 선택지를 확인하세요.")
                    label = item["options"][reply.choice]["label"]
                    # Provider-owned label, never the restored text sent to the browser.
                    originals.append(self.vault.restore(label))
                    masked.append(await self.mask_label(label))
                elif not reply.text.strip():
                    raise BadRequestError(message="답변을 입력하세요.")
                else:
                    originals.append(reply.text)
                    masked.append(await self.mask(reply.text))
            try:
                await channel.answer(question, masked)
            except LocalCliError as exc:
                raise BadRequestError(message=str(exc)) from exc
            self.history.extend(originals)
            self.advance()
            return FollowupReceipt(queued=True, preview="\n".join(masked))


_active: dict[tuple[UUID, UUID, UUID], LiveInput] = {}


@contextmanager
def register_input(
    owner: UUID | None,
    room: UUID,
    run: UUID,
    vault: DocumentVault,
    mode: PageMode | None,
    *,
    include_page_tool: bool = True,
    extra_tools: list[dict[str, Any]] | None = None,
) -> Iterator[LiveInput | None]:
    """Claude live input with gateway tools, Codex/Antigravity/API tool channels, or nothing."""
    if mode is None or owner is None:
        yield None
        return
    key = owner, room, run
    live = _active[key] = LiveInput(
        vault,
        f"{owner}:{room}:cli-live:{run}",
        mode,
        include_page_tool=include_page_tool,
        extra_tools=extra_tools,
    )
    try:
        yield live
    finally:
        live.close_page()
        live.cancel_tool_approvals()
        if live.channel is not None:
            live.channel.detach()
        _active.pop(key, None)
        revoke_previews(live.scope)


def find_input(owner: UUID, room: UUID, run: UUID) -> LiveInput:
    live = _active.get((owner, room, run))
    if live is None:
        raise NotFoundError(message="추가 입력을 받을 실행을 찾지 못했습니다.")
    return live


def has_active_runs(owner: UUID) -> bool:
    """Return True if ``owner`` currently has any live CLI/API chat run active."""
    return any(key[0] == owner for key in _active)
