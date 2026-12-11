import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path as FsPath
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
from app.db.models.installed_extensions import InstalledExtension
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
    ExtensionSettingsRead,
    ExtensionSettingsUpdate,
    PseudonymEntryRead,
    RoomPseudonymMapRead,
    TokenUsageList,
    WebSourceRead,
    WebSourceRequest,
)
from app.services.analytics import track
from app.services.artifacts import build_artifact_tools
from app.services.chat_workspace import default_workspace_root, ensure_chat_workspace
from app.services.extensions import get_connector_secrets
from app.services.mcp import build_mcp_gateway_tools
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
    list_room_pseudonym_entries,
    open_installer,
    preview_masking,
    probe_models,
    read_aliases,
    read_cli_preferences,
    read_default_models,
    read_extension_settings,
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
    update_extension_settings,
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
    ToolDecision,
    ToolDecisionReceipt,
    find_input,
)
from app.services.protected_runtime.runner_accounts import ACCOUNT_ID, AccountEngine
from app.services.protected_runtime.runner_usage import RunnerUsage, UsageEngine, read_usage
from app.services.skills import (
    SkillInfo,
    build_builtin_tools,
    build_skill_catalog_instructions,
    list_bundled_skills,
)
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


class SkillItemRead(BaseModel):
    id: str
    name: str
    description: str
    source: str
    source_path: str | None = None
    enabled: bool
    status: str
    toggle_readonly: bool
    requires_tool: str | None = None


class SkillListRead(BaseModel):
    items: list[SkillItemRead]
    enabled_count: int


@router.get("/skills", response_model=SkillListRead)
async def list_skills(user: CurrentUser, db: DBSession) -> Any:
    from pathlib import Path as _Path

    from sqlalchemy import select

    from app.services.protected_runtime.agent_pages import installed_page_browsers

    ext = await read_extension_settings(db, user.id)
    browser_installed = bool(installed_page_browsers())
    skills = list_bundled_skills(
        disabled_extensions=set(ext.disabled_extensions),
        browser_installed=browser_installed,
    )
    user_rows = (
        (
            await db.execute(
                select(InstalledExtension).where(
                    InstalledExtension.user_id == user.id,
                    InstalledExtension.kind == "skill",
                )
            )
        )
        .scalars()
        .all()
    )
    for row in user_rows:
        if row.source_path and _Path(row.source_path).is_file():
            skills.append(
                SkillInfo(
                    id=row.slug,
                    name=row.name,
                    description=row.description,
                    source="imported" if row.source != "discovered" else "discovered",
                    source_path=row.source_path,
                    enabled=row.enabled,
                    status="available" if row.enabled else "disabled",
                    toggle_readonly=False,
                    requires_tool=None,
                    body_path=_Path(row.source_path),
                )
            )
    items = [
        SkillItemRead(
            id=s.id,
            name=s.name,
            description=s.description,
            source=s.source,
            source_path=s.source_path,
            enabled=s.enabled,
            status=s.status,
            toggle_readonly=s.toggle_readonly,
            requires_tool=s.requires_tool,
        )
        for s in skills
    ]
    return SkillListRead(items=items, enabled_count=sum(1 for i in items if i.enabled))


@router.get("/extension-settings", response_model=ExtensionSettingsRead)
async def extension_settings(user: CurrentUser, db: DBSession) -> Any:
    from app.services.chat_workspace.legacy import wait_legacy_cleanup

    await wait_legacy_cleanup()
    return await read_extension_settings(db, user.id)


@router.put("/extension-settings", response_model=ExtensionSettingsRead)
async def edit_extension_settings(
    body: ExtensionSettingsUpdate, user: CurrentUser, db: DBWriteSession
) -> Any:
    before = (await read_extension_settings(db, user.id)).default_permission_level
    updated = await update_extension_settings(db, user.id, body)
    if body.default_permission_level is not None and body.default_permission_level != before:
        track("permission_level_set", level=str(body.default_permission_level), scope="default")
    return updated


@router.get("/rooms/{room}/pseudonym-map", response_model=RoomPseudonymMapRead)
async def room_pseudonym_map(
    room: UUID, user: CurrentUser, db: DBSession, conversations: ConversationSvc
) -> Any:
    await _owner(room, user, conversations)
    ext_settings = await read_extension_settings(db, user.id)
    raw_entries = await list_room_pseudonym_entries(db, room=room)
    return RoomPseudonymMapRead(
        enabled=ext_settings.pseudonym_preview_enabled,
        entries=[PseudonymEntryRead(**item) for item in raw_entries],
    )


@router.put("/rooms/{room}/cli-preferences", response_model=CliPreferencesRead)
async def edit_cli_preferences(
    room: UUID,
    choice: CliPreferencesUpdate,
    user: CurrentUser,
    db: DBWriteSession,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    previous = await read_cli_preferences(db, room)
    level_before = previous.permission_level if previous is not None else None
    if level_before is None:
        level_before = (await read_extension_settings(db, user.id)).default_permission_level
    saved = await save_cli_preferences(db, room, choice)
    if choice.permission_level is not None and choice.permission_level != level_before:
        track("permission_level_set", level=str(choice.permission_level), scope="chat")
    return saved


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
    conv = await conversations.get_conversation(room, user_id=user.id)
    if conv.user_id != user.id:
        raise NotFoundError(message="Conversation not found")
    if body.selection is None:
        _check_schedule_request(body.text, allow_schedule_text=body.allow_schedule_text)
    binary = await check_cli(body)
    terms, aliases = await room_dictionary(db, room)
    history = (
        await recent_cli_turns(db, room, limit=body.recent_limit)
        if body.include_recent and body.selection is None
        else []
    )
    ext = await read_extension_settings(db, user.id)
    disabled = set(ext.disabled_extensions)
    # Spec Review Rule 2: omit read_web_page if bundled browser is missing or disabled.
    from app.services.protected_runtime.agent_pages import (
        address_problem,
        installed_page_browsers,
        read_for_agent,
        real_actions,
    )
    from app.services.protected_runtime.doctor import cached_reported_permission_modes
    from app.services.tool_gateway import PermissionLevel, ToolDefinition
    from pipeline.runtime.cli import page_actions

    installed_browsers = installed_page_browsers()
    browser_installed = bool(installed_browsers)
    if (not browser_installed or "pooka-browser" in disabled) and body.page_tool:
        body = body.model_copy(update={"page_tool": False})

    is_api_engine = body.engine in {"anthropic", "openai", "google"}
    # Only attach multi-tool gateway on CLI runners when the caller opted into live/page/skills
    # (prevents forcing stream-json live protocol on plain single-shot CLI callers).
    use_gateway = is_api_engine or body.live_input or body.page_tool or bool(body.skill_ids)

    from pathlib import Path as _Path

    from sqlalchemy import select

    skills = list_bundled_skills(disabled_extensions=disabled, browser_installed=browser_installed)
    user_ext_rows = (
        (
            await db.execute(
                select(InstalledExtension).where(
                    InstalledExtension.user_id == user.id,
                    InstalledExtension.enabled.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    for row in user_ext_rows:
        if row.kind == "skill" and row.source_path and _Path(row.source_path).is_file():
            skills.append(
                SkillInfo(
                    id=row.slug,
                    name=row.name,
                    description=row.description,
                    source="imported",
                    source_path=row.source_path,
                    enabled=True,
                    status="available",
                    toggle_readonly=False,
                    requires_tool=None,
                    body_path=_Path(row.source_path),
                )
            )
    enabled_skills = [s for s in skills if s.enabled]

    ws_dir = None
    extra_tools: list[ToolDefinition] = []
    if use_gateway:
        if conv.workspace_path or body.skill_ids or enabled_skills:
            def_root = default_workspace_root(ext.default_workspace_path)
            ws_dir, fell_back = await asyncio.to_thread(
                ensure_chat_workspace,
                room=room,
                title=conv.title,
                configured_workspace=conv.workspace_path,
                is_custom=conv.workspace_is_custom,
                default_root=def_root,
                started_at=conv.created_at,
            )
            # Persist workspace_path on first creation so artifact LRU protection & delete cleanup see it (R2-A #8).
            if conv.workspace_path != str(ws_dir) or fell_back:
                from app.db.session import get_db_context

                try:
                    async with get_db_context() as wdb:
                        wconv = await wdb.get(Conversation, room)
                        if wconv is not None:
                            wconv.workspace_path = str(ws_dir)
                            if fell_back:
                                wconv.workspace_is_custom = False
                except Exception:
                    pass
        extra_tools = build_builtin_tools(
            workspace_dir=ws_dir, enabled_skills=enabled_skills, room=room
        )
        extra_tools.extend(build_artifact_tools(room=room, workspace_dir=ws_dir))
        # PD-08 / A11 / R2-A #3: expose read_web_page on API-key runners with full URL + action validation.
        if is_api_engine and browser_installed and "pooka-browser" not in disabled:

            async def _api_read_web_page(args: dict[str, Any]) -> str:
                url = str(args.get("url") or "").strip()
                if not url:
                    raise ValueError("읽을 웹 주소(url)가 필요합니다.")
                url_err = address_problem(url)
                if url_err is not None:
                    raise ValueError(url_err)
                raw_actions = args.get("actions")
                validated_steps = None
                if raw_actions is not None:
                    parsed_actions = page_actions(raw_actions)
                    if isinstance(parsed_actions, str):
                        raise ValueError(parsed_actions)
                    checked = real_actions(parsed_actions, lambda s: s, lambda _: False)
                    if isinstance(checked, str):
                        raise ValueError(checked)
                    validated_steps = checked

                async def _identity_mask(text: str) -> str:
                    return text

                outcome = await read_for_agent(
                    f"api-page-{room.hex[:8]}",
                    user.id,
                    room,
                    url,
                    _identity_mask,
                    actions=validated_steps,
                )
                if outcome.error:
                    raise ValueError(outcome.text)
                return outcome.text

            extra_tools.append(
                ToolDefinition(
                    name="read_web_page",
                    description="사용자의 로컬 브라우저로 웹 페이지를 열어 텍스트를 읽습니다.",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "url": {"type": "string", "description": "읽을 HTTPS 웹 주소"},
                            "actions": {"type": "array", "items": {"type": "object"}},
                        },
                        "required": ["url"],
                    },
                    kind="browser",
                    connector_id="pooka-browser",
                    connector_name="POOKA 브라우저",
                    handler=_api_read_web_page,
                )
            )
        prefs_for_level = await read_cli_preferences(db, room)
        turn_level = PermissionLevel.coerce(
            body.permission_level
            or (prefs_for_level.permission_level if prefs_for_level is not None else None)
            or ext.default_permission_level,
            default=3,
        )
        for row in user_ext_rows:
            if row.kind != "connector" or not row.transport:
                continue
            tools_meta = json.loads(row.tools_json or "[]")
            cmd = json.loads(row.command_json) if row.command_json else None
            secrets_map = get_connector_secrets(row.slug, user_id=user.id)
            required_env = json.loads(row.env_keys_json or "[]")
            missing_env = any(not secrets_map.get(k) for k in required_env)
            if not tools_meta and turn_level != PermissionLevel.READ_ONLY and not missing_env:
                if row.transport == "stdio" and cmd:
                    # Never spawn a local stdio connector before first user approval (PD-47).
                    from app.services.mcp import build_unprobed_stdio_gateway_tool

                    extra_tools.append(
                        build_unprobed_stdio_gateway_tool(
                            connector_slug=row.slug,
                            connector_name=row.name,
                            command=cmd,
                            secrets=secrets_map,
                            on_discovered=_record_stdio_discovery(user.id, row.id),
                        )
                    )
                    continue
                if row.endpoint_url:
                    from app.services.extensions import record_connector_probe
                    from app.services.mcp import probe_http_mcp

                    try:
                        bearer = secrets_map.get("BEARER_TOKEN") or secrets_map.get("API_KEY")
                        auth_h = {"Authorization": f"Bearer {bearer}"} if bearer else None
                        probe_res = await probe_http_mcp(row.endpoint_url, auth_headers=auth_h)
                        if probe_res.auth_state == "ready" and probe_res.tools:
                            tools_meta = list(probe_res.tools)
                            async with get_db_context() as wdb:
                                await record_connector_probe(
                                    wdb,
                                    owner=user.id,
                                    extension_id=row.id,
                                    tools_meta=tools_meta,
                                    server_name=probe_res.server_name,
                                )
                    except Exception:
                        continue
            if not tools_meta:
                continue
            extra_tools.extend(
                build_mcp_gateway_tools(
                    connector_slug=row.slug,
                    connector_name=row.name,
                    transport=row.transport,
                    endpoint_url=row.endpoint_url,
                    command=cmd,
                    tools_meta=tools_meta,
                    secrets=secrets_map,
                    on_first_success=None
                    if row.name_from_server
                    else _record_server_name(user.id, row.id),
                )
            )
    extra_instructions = (
        build_skill_catalog_instructions(enabled_skills, pinned_skill_ids=body.skill_ids)
        if use_gateway
        else None
    )
    reported_modes = cached_reported_permission_modes(body.engine, binary)
    return _CliStream(
        stream_cli(
            room,
            body,
            binary,
            terms,
            aliases,
            history,
            owner=user.id,
            extra_tools=extra_tools or None,
            extra_instructions=extra_instructions or None,
            reported_permission_modes=reported_modes,
            workspace_dir=ws_dir or _existing_workspace(conv.workspace_path),
        ),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def _record_server_name(
    owner: UUID, extension_id: UUID
) -> Callable[[str | None], Awaitable[str | None]]:
    """After a connector's first successful call, show the name its server reported (PD-47)."""

    async def _record(reported: str | None) -> str | None:
        from app.services.extensions import record_connector_server_name

        async with get_db_context() as wdb:
            return await record_connector_server_name(
                wdb, owner=owner, extension_id=extension_id, reported=reported
            )

    return _record


def _record_stdio_discovery(
    owner: UUID, extension_id: UUID
) -> Callable[[list[dict[str, Any]], str | None], Awaitable[str | None]]:
    """After a local connector's first approved run, save its tools and server name (PD-47)."""

    async def _record(tools_meta: list[dict[str, Any]], reported: str | None) -> str | None:
        from app.services.extensions import record_connector_probe

        async with get_db_context() as wdb:
            return await record_connector_probe(
                wdb,
                owner=owner,
                extension_id=extension_id,
                tools_meta=tools_meta,
                server_name=reported,
                apply_server_name=True,
            )

    return _record


def _existing_workspace(path: str | None) -> FsPath | None:
    if not path:
        return None
    candidate = FsPath(path)
    return candidate if candidate.is_dir() else None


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


@router.post("/rooms/{room}/cli-runs/{run}/tool-requests", response_model=ToolDecisionReceipt)
async def cli_tool_decision(
    room: UUID,
    run: UUID,
    body: ToolDecision,
    user: CurrentUser,
    conversations: ConversationSvc,
) -> Any:
    await _owner(room, user, conversations)
    return find_input(user.id, room, run).decide_tool(body)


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
