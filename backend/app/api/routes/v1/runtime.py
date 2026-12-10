import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import Receive, Scope, Send

from app.api.deps import (
    ConversationSvc,
    CurrentUser,
    DBSession,
    DBWriteSession,
    DocumentToolSvc,
    ValidAPIKey,
)
from app.core.exceptions import NotFoundError, ValidationError
from app.db.models.conversation import Conversation
from app.db.session import get_db_context
from app.schemas.browser_profile import BrowserProfiles, ProfileChoice, ProfileImport
from app.schemas.document_tools import DocumentToolList
from app.schemas.masking_preview import MaskingPreviewRead, MaskingPreviewRequest
from app.schemas.runtime import (
    ApiEngine,
    ApiKeyInput,
    ApiKeyStatus,
    ChatEngine,
    CliAccountStatus,
    CliEngine,
    CliLoginCode,
    CliPreferencesRead,
    CliPreferencesUpdate,
    CliTranscriptRead,
    DefaultModelChoice,
    TokenUsageList,
    WebSourceRead,
    WebSourceRequest,
)
from app.services.analytics import track
from app.services.monitoring.browser import open_chrome_profile
from app.services.monitoring.profiles import BrowserProfileService
from app.services.protected_runtime import (
    AliasChoice,
    CliAccountService,
    CliRequest,
    DoctorReport,
    LocalModelConfig,
    PriorityUpdate,
    alias_candidates,
    check_cli,
    cli_history,
    connect_api_key,
    disconnect_api_key,
    discover,
    forget_alias,
    open_installer,
    preview_masking,
    probe_models,
    read_aliases,
    read_cli_preferences,
    read_default_models,
    read_local_model,
    read_priorities,
    recent_cli_turns,
    room_dictionary,
    run_feed,
    runner_accounts,
    save_alias,
    save_cli_preferences,
    save_default_model,
    save_local_model,
    stream_cli,
    token_usage_totals,
    until_disconnect,
    update_priority,
)
from app.services.protected_runtime.doctor import RuntimeAccount, account_identity, desktop_release
from app.services.protected_runtime.input_plan import (
    CliInputPlanRead,
    CliInputPlanRequest,
    make_input_plan,
)
from app.services.protected_runtime.live_input import (
    AnswerInput,
    AnswerText,
    FollowupInput,
    FollowupPlanRequest,
    FollowupReceipt,
    PageDecision,
    PageDecisionReceipt,
    PageLogin,
    find_input,
)
from app.services.protected_runtime.runner_accounts import ACCOUNT_ID, AccountEngine
from app.services.protected_runtime.runner_usage import RunnerUsage, UsageEngine, read_usage
from app.services.web_reading import WebReadingService
from pipeline.runtime import block_folder, unblock_folder
from pipeline.schedule_intent import is_one_time_reminder, looks_like_schedule

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/runtime", tags=["runtime"])


@router.post("/chrome-profile")
async def chrome_profile(user: CurrentUser) -> dict[str, str]:
    result = await open_chrome_profile(user.id)
    if result.status != "CHROME_OPEN":
        raise ValidationError(
            message="Chrome 업무 프로필을 열지 못했습니다. Chrome 설치를 확인하세요."
        )
    return {"status": result.status}


@router.get("/browser-profiles", response_model=BrowserProfiles)
async def browser_profiles(user: CurrentUser, db: DBSession) -> Any:
    return await BrowserProfileService(db).read(user.id)


@router.put("/browser-profile", response_model=BrowserProfiles)
async def choose_browser_profile(body: ProfileChoice, user: CurrentUser, db: DBSession) -> Any:
    return await BrowserProfileService(db).choose(user.id, body)


@router.post("/browser-profiles/import", response_model=BrowserProfiles)
async def import_browser_profile(body: ProfileImport, user: CurrentUser, db: DBSession) -> Any:
    return await BrowserProfileService(db).import_profile(user.id, body)


@router.get("/doctor", response_model=DoctorReport)
async def doctor(user: CurrentUser, db: DBSession) -> Any:
    return DoctorReport(
        runtimes=await discover(
            await read_local_model(db, user.id), await read_default_models(db, user.id)
        ),
        priorities=await read_priorities(db, user.id),
        desktop=await desktop_release(db),
    )


@router.get("/document-tools", response_model=DocumentToolList)
async def document_tools(service: DocumentToolSvc, user: CurrentUser) -> Any:
    items = await service.statuses()
    return DocumentToolList(items=items, total=len(items))


@router.post("/masking-preview", response_model=MaskingPreviewRead)
async def masking_preview(body: MaskingPreviewRequest, user: CurrentUser) -> Any:
    """Mask sample text with the CLI chat rules on this device. Nothing is stored or logged."""
    return await preview_masking(body.text)


@router.put("/default-models/{engine}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def choose_default_model(
    engine: ChatEngine, body: DefaultModelChoice, user: CurrentUser, db: DBWriteSession
) -> None:
    await save_default_model(db, user.id, engine, body)


@router.post("/cli-accounts/{engine}/login", response_model=CliAccountStatus)
async def start_cli_login(engine: CliEngine, user: CurrentUser) -> Any:
    return await CliAccountService().start_login(engine)


@router.get("/cli-accounts/{engine}/login", response_model=CliAccountStatus)
async def cli_login_status(engine: CliEngine, user: CurrentUser) -> Any:
    return CliAccountService().status(engine)


@router.post("/cli-accounts/{engine}/login/code", response_model=CliAccountStatus)
async def submit_cli_login_code(engine: CliEngine, body: CliLoginCode, user: CurrentUser) -> Any:
    return await CliAccountService().submit_code(engine, body.code)


@router.post("/cli-accounts/{engine}/terminal", response_model=CliAccountStatus)
async def open_cli_terminal(engine: CliEngine, user: CurrentUser) -> Any:
    return await CliAccountService().open_terminal(engine)


@router.post("/cli-accounts/{engine}/install", response_model=CliAccountStatus)
async def open_cli_install(engine: CliEngine, user: CurrentUser) -> Any:
    return await CliAccountService().open_install_terminal(engine)


@router.post("/installers/ego-lite", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def open_ego_lite_install(user: CurrentUser) -> None:
    """Open the terminal on ego lite's official macOS installer, which the user confirms there."""
    await open_installer("ego-lite")


@router.delete("/cli-accounts/{engine}/login", response_model=CliAccountStatus)
async def cancel_cli_login(engine: CliEngine, user: CurrentUser) -> Any:
    return await CliAccountService().cancel_login(engine)


@router.delete("/cli-accounts/{engine}", response_model=CliAccountStatus)
async def disconnect_cli_account(engine: CliEngine, user: CurrentUser) -> Any:
    return await CliAccountService().logout(engine)


class AddedAccountRead(BaseModel):
    id: str
    label: str
    created_at: str
    active: bool
    signed_in: bool
    # A run started with this account is still going, so it cannot be removed yet.
    in_use: bool = False
    account: RuntimeAccount | None = None


class RunnerAccountList(BaseModel):
    engine: AccountEngine
    # None while the system default account is active.
    active: str | None
    accounts: list[AddedAccountRead]


class AddAccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, max_length=60)


class ActiveAccountChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")


class AddedAccountLogin(BaseModel):
    account: AddedAccountRead
    login: CliAccountStatus


async def _list_accounts(engine: AccountEngine) -> RunnerAccountList:
    listed, active = runner_accounts.accounts(engine)
    identities = await asyncio.gather(
        *(account_identity(engine, runner_accounts.home(a)) for a in listed)
    )
    return RunnerAccountList(
        engine=engine,
        active=active,
        accounts=[
            AddedAccountRead(
                id=a.id,
                label=a.label,
                created_at=a.created_at,
                active=a.id == active,
                signed_in=identity is not None,
                in_use=runner_accounts.in_use(a),
                account=identity,
            )
            for a, identity in zip(listed, identities, strict=True)
        ],
    )


@router.get("/runner-accounts/{engine}", response_model=RunnerAccountList)
async def list_runner_accounts(engine: AccountEngine, user: CurrentUser) -> Any:
    return await _list_accounts(engine)


@router.post("/runner-accounts/{engine}", response_model=AddedAccountLogin)
async def add_runner_account(
    engine: AccountEngine, body: AddAccountInput, user: CurrentUser
) -> Any:
    """Create an account folder and start the CLI's own sign-in in it."""
    added = runner_accounts.add(engine, body.label)
    try:
        login = await CliAccountService().start_login(engine, added.id)
    except BaseException:
        runner_accounts.remove(engine, added.id)
        raise
    listing = await _list_accounts(engine)
    return AddedAccountLogin(
        account=next(a for a in listing.accounts if a.id == added.id), login=login
    )


AccountId = Annotated[str, Path(pattern=ACCOUNT_ID)]


@router.post("/runner-accounts/{engine}/{account}/login", response_model=CliAccountStatus)
async def sign_in_runner_account(
    engine: AccountEngine, account: AccountId, user: CurrentUser
) -> Any:
    runner_accounts.get(engine, account)
    return await CliAccountService().start_login(engine, account)


@router.put("/runner-accounts/{engine}/active", response_model=RunnerAccountList)
async def choose_runner_account(
    engine: AccountEngine, body: ActiveAccountChoice, user: CurrentUser
) -> Any:
    """New CLI runs use this account; runs already in progress keep the one they started with."""
    runner_accounts.activate(engine, body.account)
    return await _list_accounts(engine)


@router.delete("/runner-accounts/{engine}/{account}", response_model=RunnerAccountList)
async def remove_runner_account(
    engine: AccountEngine, account: AccountId, user: CurrentUser
) -> Any:
    chosen = runner_accounts.ensure_removable(engine, account)
    folder = str(runner_accounts.home(chosen))
    # No new run may start on the account between this check and its deletion.
    block_folder(folder)
    try:
        # Signing out removes keychain items the CLI keeps outside the folder. A missing CLI or a
        # failed sign-out still removes the account, as the user asked.
        try:
            await CliAccountService().logout(engine, account)
        except Exception as exc:
            logger.warning(
                "Sign-out before removing a %s account failed: %s", engine, type(exc).__name__
            )
        runner_accounts.remove(engine, account)
    finally:
        unblock_folder(folder)
    return await _list_accounts(engine)


@router.get("/runner-usage/{engine}", response_model=RunnerUsage)
async def runner_usage(
    engine: UsageEngine, user: CurrentUser, refresh: Annotated[bool, Query()] = False
) -> Any:
    """Plan usage of the runner's active account, read with the CLI's own command."""
    return await read_usage(engine, refresh=refresh)


# Only the desktop main process holds the app key: it decrypts the user's provider key from the
# OS keychain and hands it over here. The app screen never sends or receives the key.
@router.put("/api-keys/{engine}", response_model=ApiKeyStatus)
async def connect_api_runner(engine: ApiEngine, body: ApiKeyInput, _: ValidAPIKey) -> Any:
    connected = await connect_api_key(engine, body.key, verify=body.verify)
    if body.verify:
        track("api_runner_connected", provider=engine)
    return connected


@router.delete("/api-keys/{engine}", response_model=ApiKeyStatus)
async def disconnect_api_runner(engine: ApiEngine, _: ValidAPIKey) -> Any:
    return disconnect_api_key(engine)


@router.put("/priorities", response_model=dict[str, list[str]])
async def priorities(change: PriorityUpdate, user: CurrentUser, db: DBSession) -> Any:
    return await update_priority(db, user.id, change)


async def _owner(room: UUID, user: CurrentUser, conversations: ConversationSvc) -> None:
    row = await conversations.get_conversation(room, user_id=user.id)
    if row.user_id != user.id:
        raise NotFoundError(message="Conversation not found")


@router.get("/rooms/{room}/aliases", response_model=list[AliasChoice])
async def aliases(
    room: UUID, user: CurrentUser, db: DBSession, conversations: ConversationSvc
) -> Any:
    await _owner(room, user, conversations)
    return await read_aliases(db, room)


@router.put("/rooms/{room}/aliases", response_model=list[AliasChoice])
async def edit_alias(
    room: UUID,
    choice: AliasChoice,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    await save_alias(db, room, choice)
    return await read_aliases(db, room)


class AliasRemoval(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    alias: str = Field(min_length=1, max_length=256)


@router.delete("/rooms/{room}/aliases", response_model=list[AliasChoice])
async def remove_alias(
    room: UUID,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
    change: AliasRemoval,
) -> Any:
    await _owner(room, user, conversations)
    await forget_alias(db, room, change.alias)
    return await read_aliases(db, room)


class CandidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=256)
    masters: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(max_length=512)
    kind: str = Field(pattern="^(ORG|PER|ADDR|TERM)$")


@router.post("/rooms/{room}/alias-candidates", response_model=list[tuple[str, int]])
async def suggest(
    room: UUID, body: CandidateRequest, user: CurrentUser, conversations: ConversationSvc
) -> Any:
    await _owner(room, user, conversations)
    return alias_candidates(body.text, body.masters, body.kind)


@router.get("/rooms/{room}/cli-chat", response_model=CliTranscriptRead)
async def cli_transcript(
    room: UUID, user: CurrentUser, db: DBSession, conversations: ConversationSvc
) -> Any:
    await _owner(room, user, conversations)
    history = await cli_history(db, room)
    return CliTranscriptRead(
        messages=history["messages"], preferences=await read_cli_preferences(db, room)
    )


@router.get("/token-usage", response_model=TokenUsageList)
async def token_usage(user: CurrentUser, db: DBSession) -> Any:
    """Tokens each API key runner used across the user's saved rooms."""
    items = await token_usage_totals(db, user_id=user.id)
    return TokenUsageList(items=items, total=len(items))


@router.get("/rooms/{room}/token-usage", response_model=TokenUsageList)
async def room_token_usage(
    room: UUID, user: CurrentUser, db: DBSession, conversations: ConversationSvc
) -> Any:
    """Tokens each API key runner used in one room."""
    await _owner(room, user, conversations)
    items = await token_usage_totals(db, user_id=user.id, room=room)
    return TokenUsageList(items=items, total=len(items))


@router.put("/rooms/{room}/cli-preferences", response_model=CliPreferencesRead)
async def edit_cli_preferences(
    room: UUID,
    choice: CliPreferencesUpdate,
    user: CurrentUser,
    db: DBWriteSession,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    return await save_cli_preferences(db, room, choice)


def _check_schedule_request(text: str, *, allow_schedule_text: bool = False) -> None:
    if allow_schedule_text:
        return
    if is_one_time_reminder(text):
        raise ValidationError(message="현재 POOKA에서는 반복 예약만 지원합니다.")
    if looks_like_schedule(text):
        raise ValidationError(message="예약 요청은 POOKA의 예약 제안에서 확인하세요.")


class _CliStream(StreamingResponse):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await until_disconnect(Request(scope, receive), self.stream_response(send))
        except (asyncio.CancelledError, ConnectionError):
            pass
        finally:
            close = getattr(self.body_iterator, "aclose", None)
            if close:
                await close()


@router.post("/rooms/{room}/cli-input-plan", response_model=CliInputPlanRead)
async def cli_input_plan(
    room: UUID,
    body: CliInputPlanRequest,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    _check_schedule_request(body.text, allow_schedule_text=body.allow_schedule_text)
    terms, aliases = await room_dictionary(db, room)
    history = (
        await recent_cli_turns(db, room, limit=body.recent_limit) if body.include_recent else []
    )
    return await make_input_plan(user.id, room, body, terms, aliases, history)


@router.post("/rooms/{room}/cli-chat", response_model=None)
async def cli_chat(
    room: UUID, body: CliRequest, user: CurrentUser, db: DBSession, conversations: ConversationSvc
) -> StreamingResponse:
    await _owner(room, user, conversations)
    if body.selection is None:
        _check_schedule_request(body.text, allow_schedule_text=body.allow_schedule_text)
    binary = await check_cli(body)
    terms, aliases = await room_dictionary(db, room)
    history = (
        await recent_cli_turns(db, room, limit=body.recent_limit)
        if body.include_recent and body.selection is None
        else []
    )
    return _CliStream(
        stream_cli(room, body, binary, terms, aliases, history, owner=user.id),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/rooms/{room}/web-sources", response_model=WebSourceRead)
async def read_web_source(
    room: UUID,
    body: WebSourceRequest,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
) -> Any:
    """Read one page in the user's browser profile so its text can join a chat message."""
    await _owner(room, user, conversations)
    result = await WebReadingService(db).read(room, user.id, body.url)
    if result.status == "COLLECTED":
        track("attachment_added", kind="page")
    return result


@router.post("/rooms/{room}/cli-runs/{run}/input", response_model=FollowupReceipt)
async def cli_followup(
    room: UUID,
    run: UUID,
    body: FollowupInput,
    user: CurrentUser,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    if body.selection is None:
        _check_schedule_request(body.text, allow_schedule_text=body.allow_schedule_text)
    return await find_input(user.id, room, run).append(body)


@router.post("/rooms/{room}/cli-runs/{run}/input-plan", response_model=CliInputPlanRead)
async def cli_followup_plan(
    room: UUID,
    run: UUID,
    body: FollowupPlanRequest,
    user: CurrentUser,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    _check_schedule_request(body.text, allow_schedule_text=body.allow_schedule_text)
    return await find_input(user.id, room, run).plan(body)


@router.post("/rooms/{room}/cli-runs/{run}/page-requests", response_model=PageDecisionReceipt)
async def cli_page_decision(
    room: UUID,
    run: UUID,
    body: PageDecision,
    user: CurrentUser,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    return await find_input(user.id, room, run).decide_page(body)


@router.post("/rooms/{room}/cli-runs/{run}/page-logins", response_model=PageDecisionReceipt)
async def cli_page_login(
    room: UUID,
    run: UUID,
    body: PageLogin,
    user: CurrentUser,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    return find_input(user.id, room, run).resolve_login(body)


@router.post("/rooms/{room}/cli-runs/{run}/answer", response_model=FollowupReceipt)
async def cli_answer(
    room: UUID,
    run: UUID,
    body: AnswerInput,
    user: CurrentUser,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    for value in body.answers:
        if isinstance(value, AnswerText):
            _check_schedule_request(value.text)
    return await find_input(user.id, room, run).answer(body)


@router.get("/rooms/{room}/cli-runs/{run}/events", response_model=None)
async def cli_run_events(
    room: UUID,
    run: UUID,
    user: CurrentUser,
    conversations: ConversationSvc,
    after: int = Query(0, ge=0, le=2**31, description="Last display sequence the viewer has"),
) -> StreamingResponse:
    """Read-only display events of one app-started CLI attempt. Never starts or stops a run."""
    await _owner(room, user, conversations)
    feed = run_feed(room, run, user.id)
    owner = user.id

    async def alive() -> bool:
        async with get_db_context() as db:
            row = await db.get(Conversation, room)
            return row is not None and row.user_id == owner

    async def lines() -> AsyncGenerator[bytes]:
        async for item in feed.follow(after, alive):
            yield (json.dumps(item, ensure_ascii=False) + "\n").encode()

    return _CliStream(
        lines(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


class LocalProbe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_url: str = Field(min_length=1, max_length=256)


class ModelList(BaseModel):
    base_url: str
    models: list[str]


@router.get("/local-model", response_model=LocalModelConfig)
async def local_model(user: CurrentUser, db: DBSession) -> Any:
    return await read_local_model(db, user.id)


@router.post("/local-model/probe", response_model=ModelList)
async def probe_local(body: LocalProbe, user: CurrentUser) -> Any:
    return await probe_models(body.base_url)


@router.put("/local-model", response_model=LocalModelConfig)
async def set_local(choice: LocalModelConfig, user: CurrentUser, db: DBSession) -> Any:
    return await save_local_model(db, user.id, choice)
