"""Unified Extensions catalog, single-box add, plugin import, discovery, and secrets API (Phase 3-4)."""

import json
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, DBSession, DBWriteSession, ValidAPIKey
from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.models.installed_extensions import InstalledExtension
from app.schemas.runtime import ExtensionSettingsUpdate
from app.services.extensions import (
    delete_connector_secrets,
    discover_cli_extensions,
    get_connector_secrets,
    has_connector_secrets,
    set_connector_secrets,
)
from app.services.mcp import (
    parse_single_box_input,
    probe_http_mcp,
    probe_stdio_mcp,
)
from app.services.plugins import inspect_plugin_folder, inspect_plugin_zip
from app.services.protected_runtime.doctor import discover
from app.services.protected_runtime.preferences import (
    read_default_models,
    read_extension_settings,
    read_local_model,
    update_extension_settings,
)
from app.services.skills import list_bundled_skills

router = APIRouter(prefix="/extensions", tags=["extensions"])


class ExtensionChildRead(BaseModel):
    slug: str
    kind: str
    name: str
    description: str
    enabled: bool
    status: str
    trusted: bool = False
    transport: str | None = None
    remote_host: str | None = None
    env_keys: list[str] = Field(default_factory=list)
    tool_names: list[str] = Field(default_factory=list)


class ExtensionItemRead(BaseModel):
    slug: str
    kind: str  # skill | connector | plugin
    name: str
    description: str
    source: str  # bundled | imported | discovered | manual
    source_path: str | None = None
    enabled: bool
    status: str  # available | linked | trusted | login_needed | config_needed | missing | offline
    toggle_readonly: bool = False
    can_delete: bool = True
    trusted: bool = False
    transport: str | None = None
    remote_host: str | None = None
    env_keys: list[str] = Field(default_factory=list)
    tool_names: list[str] = Field(default_factory=list)
    children: list[ExtensionChildRead] = Field(default_factory=list)


class RunnerSupportRead(BaseModel):
    id: str
    label: str
    version: str | None = None
    status: str  # all | needs_update | needs_install | needs_login | not_connected | unsupported
    detail: str = ""


class ExtensionsCatalogRead(BaseModel):
    default_permission_level: int
    discovered: list[ExtensionItemRead]
    enabled: list[ExtensionItemRead]
    disabled: list[ExtensionItemRead]
    runners: list[RunnerSupportRead]
    enabled_top_level_count: int


class SingleBoxPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=100_000)


class PreviewCandidateRead(BaseModel):
    slug: str
    kind: str
    name: str
    transport: str | None = None
    remote_host: str | None = None
    command_preview: str | None = None
    env_keys: list[str] = Field(default_factory=list)
    auth_state: str = "ready"
    tools: list[str] = Field(default_factory=list)


class SingleBoxPreviewRead(BaseModel):
    input_kind: str
    connectors: list[PreviewCandidateRead]
    skills: list[PreviewCandidateRead]
    skipped_hooks: int = 0
    skipped_executables: int = 0


class SingleBoxAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=100_000)
    probe_local: bool = True


class SingleBoxAddResult(BaseModel):
    added: int
    skipped: int
    items: list[str]


class ExtensionToggleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class ExtensionTrustBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trusted: bool


class ExtensionSecretsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, str]


class DiscoveryDismissBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slugs: list[str] = Field(default_factory=list)


def _user_extensions_dir(user_id: UUID) -> Path:
    base = settings.sqlite_db_path.parent / "extensions" / str(user_id)
    base.mkdir(parents=True, exist_ok=True)
    return base


def _store_skill_copy(user_id: UUID, slug: str, body: str) -> Path:
    dest = _user_extensions_dir(user_id) / "skills" / slug / "SKILL.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(body, encoding="utf-8")
    return dest


def _connector_status(row: InstalledExtension, *, trusted: set[str], user_id: UUID) -> str:
    if row.auth_state == "offline":
        return "offline"
    if row.auth_state == "login_needed":
        return "login_needed"
    env_keys = json.loads(row.env_keys_json or "[]")
    if env_keys and not has_connector_secrets(row.slug, env_keys, user_id=user_id):
        return "config_needed"
    if row.slug in trusted:
        return "trusted"
    return "linked" if row.transport == "http" else "available"


def _runner_support_status(rt: Any) -> RunnerSupportRead:
    if rt.available and getattr(rt, "multi_tool", True):
        return RunnerSupportRead(id=rt.id, label=rt.label, version=rt.version, status="all")
    if rt.available and not getattr(rt, "multi_tool", True):
        return RunnerSupportRead(
            id=rt.id,
            label=rt.label,
            version=rt.version,
            status="needs_update",
            detail=rt.detail,
        )
    if rt.id in ("anthropic", "openai", "google"):
        return RunnerSupportRead(
            id=rt.id, label=rt.label, version=rt.version, status="not_connected", detail=rt.detail
        )
    if not rt.installed:
        return RunnerSupportRead(
            id=rt.id, label=rt.label, version=rt.version, status="needs_install", detail=rt.detail
        )
    if rt.protocol == "unsupported":
        return RunnerSupportRead(
            id=rt.id, label=rt.label, version=rt.version, status="needs_update", detail=rt.detail
        )
    return RunnerSupportRead(
        id=rt.id, label=rt.label, version=rt.version, status="needs_login", detail=rt.detail
    )


@router.get("", response_model=ExtensionsCatalogRead)
async def get_extensions_catalog(user: CurrentUser, db: DBSession) -> Any:
    ext_settings = await read_extension_settings(db, user.id)
    disabled_set = set(ext_settings.disabled_extensions)
    trusted_set = set(ext_settings.trusted_connectors)
    dismissed_set = set(ext_settings.dismissed_discoveries)

    from app.services.protected_runtime.agent_pages import installed_page_browsers

    browser_installed = bool(installed_page_browsers())

    enabled_items: list[ExtensionItemRead] = []
    disabled_items: list[ExtensionItemRead] = []

    # 1. Bundled Browser connector (no delete menu; toggle_readonly when missing)
    browser_enabled = browser_installed and "pooka-browser" not in disabled_set
    browser_status = (
        "missing"
        if not browser_installed
        else ("trusted" if "pooka-browser" in trusted_set else "available")
    )
    browser_item = ExtensionItemRead(
        slug="pooka-browser",
        kind="connector",
        name="브라우저",
        description="내 브라우저로 웹 페이지를 읽습니다.",
        source="bundled",
        enabled=browser_enabled,
        status=browser_status,
        toggle_readonly=not browser_installed,
        can_delete=False,
        trusted="pooka-browser" in trusted_set,
        tool_names=["read_web_page"],
    )
    (enabled_items if browser_enabled else disabled_items).append(browser_item)

    # 2. Bundled skills (Archify strictly excluded per PD-12)
    for sk in list_bundled_skills(
        disabled_extensions=disabled_set, browser_installed=browser_installed
    ):
        item = ExtensionItemRead(
            slug=sk.id,
            kind="skill",
            name=sk.name,
            description=sk.description,
            source="bundled",
            enabled=sk.enabled,
            status=sk.status,
            toggle_readonly=sk.toggle_readonly,
            can_delete=False,
        )
        (enabled_items if sk.enabled else disabled_items).append(item)

    # 3. User-installed extensions (skills, connectors, plugins with children)
    rows = list(
        (
            await db.execute(
                select(InstalledExtension)
                .where(InstalledExtension.user_id == user.id)
                .order_by(InstalledExtension.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    installed_slugs = {r.slug for r in rows}
    children_by_parent: dict[UUID, list[InstalledExtension]] = {}
    top_rows: list[InstalledExtension] = []
    for row in rows:
        if row.parent_plugin_id is not None:
            children_by_parent.setdefault(row.parent_plugin_id, []).append(row)
        else:
            top_rows.append(row)

    for row in top_rows:
        child_reads: list[ExtensionChildRead] = []
        for ch in children_by_parent.get(row.id, []):
            ch_tools = [
                str(t.get("name"))
                for t in json.loads(ch.tools_json or "[]")
                if isinstance(t, dict) and t.get("name")
            ]
            child_reads.append(
                ExtensionChildRead(
                    slug=ch.slug,
                    kind=ch.kind,
                    name=ch.name,
                    description=ch.description,
                    enabled=ch.enabled,
                    status=(
                        _connector_status(ch, trusted=trusted_set, user_id=user.id)
                        if ch.kind == "connector"
                        else "available"
                    ),
                    trusted=ch.slug in trusted_set,
                    transport=ch.transport,
                    remote_host=urlparse(ch.endpoint_url).hostname if ch.endpoint_url else None,
                    env_keys=json.loads(ch.env_keys_json or "[]"),
                    tool_names=ch_tools,
                )
            )
        tools_list = [
            str(t.get("name"))
            for t in json.loads(row.tools_json or "[]")
            if isinstance(t, dict) and t.get("name")
        ]
        st = (
            _connector_status(row, trusted=trusted_set, user_id=user.id)
            if row.kind == "connector"
            else "available"
        )
        item = ExtensionItemRead(
            slug=row.slug,
            kind=row.kind,
            name=row.name,
            description=row.description,
            source=row.source,
            source_path=row.source_path,
            enabled=row.enabled,
            status=st,
            toggle_readonly=False,
            can_delete=True,
            trusted=row.slug in trusted_set,
            transport=row.transport,
            remote_host=urlparse(row.endpoint_url).hostname if row.endpoint_url else None,
            env_keys=json.loads(row.env_keys_json or "[]"),
            tool_names=tools_list,
            children=child_reads,
        )
        (enabled_items if row.enabled else disabled_items).append(item)

    # 4. Read-only CLI auto-discovery (never spawns stdio commands)
    discovered = [
        ExtensionItemRead(
            slug=d.slug,
            kind=d.kind,
            name=d.name,
            description=d.description,
            source="discovered",
            source_path=d.source_path,
            enabled=False,
            status="login_needed" if d.transport == "http" else "available",
            can_delete=False,
            transport=d.transport,
            remote_host=urlparse(d.endpoint_url).hostname if d.endpoint_url else None,
            env_keys=list(d.env_keys),
        )
        for d in discover_cli_extensions(
            installed_slugs=installed_slugs, dismissed_slugs=dismissed_set
        )
    ]

    # 5. Runner support summary
    runtimes = await discover(
        await read_local_model(db, user.id), await read_default_models(db, user.id)
    )
    chat_runners = [
        _runner_support_status(r)
        for r in runtimes
        if r.id in ("claude", "codex", "agy", "anthropic", "openai", "google")
    ]

    # Enabled top-level count excluding offline & missing (F9)
    usable_enabled = sum(1 for item in enabled_items if item.status not in ("offline", "missing"))

    return ExtensionsCatalogRead(
        default_permission_level=ext_settings.default_permission_level,
        discovered=discovered,
        enabled=enabled_items,
        disabled=disabled_items,
        runners=chat_runners,
        enabled_top_level_count=usable_enabled,
    )


@router.post("/preview", response_model=SingleBoxPreviewRead)
async def preview_single_box(body: SingleBoxPreviewRequest, user: CurrentUser) -> Any:
    """Parse pasted URL/command/JSON/TOML/SKILL.md without spawning any local command (PD-02)."""
    parsed = parse_single_box_input(body.text)
    connectors_out: list[PreviewCandidateRead] = []
    for c in parsed.connectors:
        auth_state = "ready"
        tools: list[str] = []
        if c.transport == "http" and c.endpoint_url:
            probe = await probe_http_mcp(c.endpoint_url)
            auth_state = probe.auth_state
            tools = [str(t.get("name")) for t in probe.tools if t.get("name")]
        connectors_out.append(
            PreviewCandidateRead(
                slug=c.slug,
                kind="connector",
                name=c.name,
                transport=c.transport,
                remote_host=c.remote_host,
                command_preview=" ".join(c.command) if c.command else None,
                env_keys=list(c.env_keys),
                auth_state=auth_state,
                tools=tools,
            )
        )
    skills_out = [
        PreviewCandidateRead(slug=s.slug, kind="skill", name=s.name) for s in parsed.skills
    ]
    return SingleBoxPreviewRead(
        input_kind=parsed.input_kind,
        connectors=connectors_out,
        skills=skills_out,
    )


@router.post("/add", response_model=SingleBoxAddResult)
async def add_from_single_box(
    body: SingleBoxAddRequest, user: CurrentUser, db: DBWriteSession
) -> Any:
    """Commit parsed connectors/skills from the single-box input."""
    parsed = parse_single_box_input(body.text)
    existing_slugs = set(
        (
            await db.execute(
                select(InstalledExtension.slug).where(InstalledExtension.user_id == user.id)
            )
        )
        .scalars()
        .all()
    )
    added: list[str] = []
    skipped = 0

    for sk in parsed.skills:
        if sk.slug in existing_slugs:
            skipped += 1
            continue
        copied = _store_skill_copy(user.id, sk.slug, sk.body)
        db.add(
            InstalledExtension(
                user_id=user.id,
                slug=sk.slug,
                kind="skill",
                name=sk.name,
                description=sk.description,
                source="manual",
                source_path=str(copied),
                enabled=True,
            )
        )
        existing_slugs.add(sk.slug)
        added.append(sk.slug)

    for c in parsed.connectors:
        if c.slug in existing_slugs:
            skipped += 1
            continue
        auth_state = "config_needed" if c.env_keys else "ready"
        tools_meta: list[dict[str, Any]] = []
        if c.transport == "http" and c.endpoint_url:
            probe = await probe_http_mcp(c.endpoint_url)
            auth_state = probe.auth_state
            tools_meta = probe.tools
        elif c.transport == "stdio" and c.command and body.probe_local and not c.env_keys:
            probe = await probe_stdio_mcp(list(c.command))
            auth_state = probe.auth_state
            tools_meta = probe.tools
        db.add(
            InstalledExtension(
                user_id=user.id,
                slug=c.slug,
                kind="connector",
                name=c.name,
                description=c.endpoint_url or " ".join(c.command),
                source="manual",
                enabled=True,
                transport=c.transport,
                endpoint_url=c.endpoint_url,
                command_json=json.dumps(list(c.command)) if c.command else None,
                env_keys_json=json.dumps(list(c.env_keys)),
                tools_json=json.dumps(tools_meta, ensure_ascii=False),
                auth_state=auth_state,
            )
        )
        existing_slugs.add(c.slug)
        added.append(c.slug)

    if not added and skipped > 0:
        raise BadRequestError(message="이미 등록된 확장입니다.")
    await db.flush()
    return SingleBoxAddResult(added=len(added), skipped=skipped, items=added)


def _plugin_preview_summary(preview: Any, *, committed: bool = False) -> dict[str, Any]:
    return {
        "slug": preview.slug,
        "name": preview.name,
        "description": preview.description,
        "format": preview.format,
        "skills": [{"slug": s.slug, "name": s.name} for s in preview.skills],
        "connectors": [
            {
                "slug": c.slug,
                "name": c.name,
                "transport": c.transport,
                "remote_host": c.remote_host,
                "env_keys": list(c.env_keys),
            }
            for c in preview.connectors
        ],
        "skipped_hooks": preview.skipped_hooks,
        "skipped_executables": preview.skipped_executables,
        "committed": committed,
    }


async def _commit_plugin_preview(db: Any, user_id: UUID, preview: Any) -> None:
    if preview.format == "standalone_skill" and len(preview.skills) == 1 and not preview.connectors:
        sk = preview.skills[0]
        existing = (
            await db.execute(
                select(InstalledExtension).where(
                    InstalledExtension.user_id == user_id, InstalledExtension.slug == sk.slug
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise BadRequestError(message="이미 등록된 확장입니다.")
        copied = _store_skill_copy(user_id, sk.slug, sk.body)
        db.add(
            InstalledExtension(
                user_id=user_id,
                slug=sk.slug,
                kind="skill",
                name=sk.name,
                description=sk.description,
                source="imported",
                source_path=str(copied),
                enabled=True,
            )
        )
        await db.flush()
        return

    existing_plugin = (
        await db.execute(
            select(InstalledExtension).where(
                InstalledExtension.user_id == user_id, InstalledExtension.slug == preview.slug
            )
        )
    ).scalar_one_or_none()
    if existing_plugin is not None:
        raise BadRequestError(message="이미 등록된 확장입니다.")

    parent = InstalledExtension(
        user_id=user_id,
        slug=preview.slug,
        kind="plugin",
        name=preview.name,
        description=preview.description,
        source="imported",
        source_path=preview.source_label,
        enabled=True,
    )
    db.add(parent)
    await db.flush()

    existing_slugs = set(
        (
            await db.execute(
                select(InstalledExtension.slug).where(InstalledExtension.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )

    def _unique_child_slug(base: str) -> str:
        cand = base[:150]
        idx = 2
        while cand in existing_slugs:
            cand = f"{base[:140]}-{idx}"
            idx += 1
        existing_slugs.add(cand)
        return cand

    for sk in preview.skills:
        child_slug = _unique_child_slug(f"{preview.slug}-{sk.slug}")
        copied = _store_skill_copy(user_id, child_slug, sk.body)
        db.add(
            InstalledExtension(
                user_id=user_id,
                slug=child_slug,
                kind="skill",
                name=sk.name,
                description=sk.description,
                source="imported",
                source_path=str(copied),
                enabled=True,
                parent_plugin_id=parent.id,
            )
        )

    for c in preview.connectors:
        child_slug = _unique_child_slug(f"{preview.slug}-{c.slug}")
        db.add(
            InstalledExtension(
                user_id=user_id,
                slug=child_slug,
                kind="connector",
                name=c.name,
                description=c.endpoint_url or " ".join(c.command),
                source="imported",
                enabled=True,
                parent_plugin_id=parent.id,
                transport=c.transport,
                endpoint_url=c.endpoint_url,
                command_json=json.dumps(list(c.command)) if c.command else None,
                env_keys_json=json.dumps(list(c.env_keys)),
                auth_state="login_needed"
                if c.transport == "http"
                else ("config_needed" if c.env_keys else "ready"),
            )
        )
    await db.flush()


@router.post("/import-plugin")
async def import_plugin(
    user: CurrentUser,
    db: DBWriteSession,
    file: UploadFile | None = File(default=None),
    folder_path: str | None = Form(default=None),
    commit: bool = Form(default=False),
) -> dict[str, Any]:
    """Preview (`commit=False`) or import (`commit=True`) a plugin ZIP/.mcpb/folder (F6, PD-03)."""
    if file is not None:
        raw = await file.read()
        preview = inspect_plugin_zip(raw, filename=file.filename or "plugin.zip")
    elif folder_path and folder_path.strip():
        preview = inspect_plugin_folder(Path(folder_path.strip()))
    else:
        raise BadRequestError(
            message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
        )

    if not commit:
        return _plugin_preview_summary(preview, committed=False)

    await _commit_plugin_preview(db, user.id, preview)
    return _plugin_preview_summary(preview, committed=True)


@router.post("/discovery/enable-all", response_model=SingleBoxAddResult)
async def enable_all_discovered(user: CurrentUser, db: DBWriteSession) -> Any:
    """Enable all discovered CLI skills & connectors without spawning local stdio commands (PD-13)."""
    ext_settings = await read_extension_settings(db, user.id)
    installed = set(
        (
            await db.execute(
                select(InstalledExtension.slug).where(InstalledExtension.user_id == user.id)
            )
        )
        .scalars()
        .all()
    )
    items = discover_cli_extensions(
        installed_slugs=installed, dismissed_slugs=set(ext_settings.dismissed_discoveries)
    )
    added: list[str] = []
    for d in items:
        if d.kind == "skill" and d.body_path and d.body_path.is_file():
            body = d.body_path.read_text(encoding="utf-8", errors="replace")
            copied = _store_skill_copy(user.id, d.slug, body)
            db.add(
                InstalledExtension(
                    user_id=user.id,
                    slug=d.slug,
                    kind="skill",
                    name=d.name,
                    description=d.description,
                    source="discovered",
                    source_path=str(copied),
                    enabled=True,
                )
            )
            added.append(d.slug)
        elif d.kind == "connector":
            # Never spawn stdio command during auto-enable; remote connectors wait for sign-in
            db.add(
                InstalledExtension(
                    user_id=user.id,
                    slug=d.slug,
                    kind="connector",
                    name=d.name,
                    description=d.description,
                    source="discovered",
                    source_path=d.source_path,
                    enabled=True,
                    transport=d.transport,
                    endpoint_url=d.endpoint_url,
                    command_json=json.dumps(list(d.command)) if d.command else None,
                    env_keys_json=json.dumps(list(d.env_keys)),
                    auth_state="login_needed"
                    if d.transport == "http"
                    else ("config_needed" if d.env_keys else "ready"),
                )
            )
            added.append(d.slug)
        elif d.kind == "plugin" and d.source_path and Path(d.source_path).is_dir():
            try:
                p_preview = inspect_plugin_folder(Path(d.source_path))
                await _commit_plugin_preview(db, user.id, p_preview)
                added.append(d.slug)
            except BadRequestError:
                continue
    await db.flush()
    return SingleBoxAddResult(added=len(added), skipped=0, items=added)


@router.post("/discovery/enable/{slug}", response_model=SingleBoxAddResult)
async def enable_single_discovered(slug: str, user: CurrentUser, db: DBWriteSession) -> Any:
    """Enable a single discovered skill, connector, or plugin without enabling others (B9)."""
    ext_settings = await read_extension_settings(db, user.id)
    installed = set(
        (
            await db.execute(
                select(InstalledExtension.slug).where(InstalledExtension.user_id == user.id)
            )
        )
        .scalars()
        .all()
    )
    items = discover_cli_extensions(installed_slugs=installed)
    target = next((d for d in items if d.slug == slug), None)
    if target is None:
        raise NotFoundError(message="발견된 확장을 찾을 수 없습니다.")
    added: list[str] = []
    if target.kind == "skill" and target.body_path and target.body_path.is_file():
        body = target.body_path.read_text(encoding="utf-8", errors="replace")
        copied = _store_skill_copy(user.id, target.slug, body)
        db.add(
            InstalledExtension(
                user_id=user.id,
                slug=target.slug,
                kind="skill",
                name=target.name,
                description=target.description,
                source="discovered",
                source_path=str(copied),
                enabled=True,
            )
        )
        added.append(target.slug)
    elif target.kind == "connector":
        db.add(
            InstalledExtension(
                user_id=user.id,
                slug=target.slug,
                kind="connector",
                name=target.name,
                description=target.description,
                source="discovered",
                source_path=target.source_path,
                enabled=True,
                transport=target.transport,
                endpoint_url=target.endpoint_url,
                command_json=json.dumps(list(target.command)) if target.command else None,
                env_keys_json=json.dumps(list(target.env_keys)),
                auth_state="login_needed"
                if target.transport == "http"
                else ("config_needed" if target.env_keys else "ready"),
            )
        )
        added.append(target.slug)
    elif target.kind == "plugin" and target.source_path and Path(target.source_path).is_dir():
        p_preview = inspect_plugin_folder(Path(target.source_path))
        await _commit_plugin_preview(db, user.id, p_preview)
        added.append(target.slug)
    # Remove from dismissed list if previously dismissed
    if slug in ext_settings.dismissed_discoveries:
        remaining = [s for s in ext_settings.dismissed_discoveries if s != slug]
        await update_extension_settings(
            db, user.id, ExtensionSettingsUpdate(dismissed_discoveries=remaining)
        )
    await db.flush()
    return SingleBoxAddResult(added=len(added), skipped=0, items=added)


@router.post("/discovery/dismiss")
async def dismiss_discovered(
    body: DiscoveryDismissBody, user: CurrentUser, db: DBWriteSession
) -> dict[str, int]:
    """Remember dismissed discovered slugs so the banner does not reappear for them (F3)."""
    ext_settings = await read_extension_settings(db, user.id)
    installed = set(
        (
            await db.execute(
                select(InstalledExtension.slug).where(InstalledExtension.user_id == user.id)
            )
        )
        .scalars()
        .all()
    )
    target_slugs = set(body.slugs)
    if not target_slugs:
        target_slugs = {
            d.slug
            for d in discover_cli_extensions(
                installed_slugs=installed,
                dismissed_slugs=set(ext_settings.dismissed_discoveries),
            )
        }
    merged = sorted(set(ext_settings.dismissed_discoveries) | target_slugs)
    await update_extension_settings(
        db, user.id, ExtensionSettingsUpdate(dismissed_discoveries=merged)
    )
    return {"dismissed": len(target_slugs)}


@router.put("/{slug}/toggle")
async def toggle_extension(
    slug: str, body: ExtensionToggleBody, user: CurrentUser, db: DBWriteSession
) -> dict[str, Any]:
    """Enable or disable a bundled or user-installed extension (propagates to plugin children)."""
    row = (
        await db.execute(
            select(InstalledExtension).where(
                InstalledExtension.user_id == user.id, InstalledExtension.slug == slug
            )
        )
    ).scalar_one_or_none()
    if row is not None:
        row.enabled = body.enabled
        # Propagate plugin toggle to children (F7)
        if row.kind == "plugin":
            children = (
                (
                    await db.execute(
                        select(InstalledExtension).where(
                            InstalledExtension.user_id == user.id,
                            InstalledExtension.parent_plugin_id == row.id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            for child in children:
                child.enabled = body.enabled
        await db.flush()
        return {"slug": slug, "enabled": row.enabled}

    # Bundled extension toggle (respecting Rule 4 readonly guard + real browser availability)
    from app.services.protected_runtime.agent_pages import installed_page_browsers

    ext_settings = await read_extension_settings(db, user.id)
    browser_installed = bool(installed_page_browsers())
    bundled = {s.id: s for s in list_bundled_skills(browser_installed=browser_installed)}
    if slug == "pooka-browser" and not browser_installed:
        raise BadRequestError(message="이 동봉 항목은 현재 상태에서 변경할 수 없습니다.")
    if slug in bundled and bundled[slug].toggle_readonly:
        raise BadRequestError(message="이 동봉 항목은 현재 상태에서 변경할 수 없습니다.")
    disabled = set(ext_settings.disabled_extensions)
    if body.enabled:
        disabled.discard(slug)
    else:
        disabled.add(slug)
    await update_extension_settings(
        db, user.id, ExtensionSettingsUpdate(disabled_extensions=sorted(disabled))
    )
    return {"slug": slug, "enabled": body.enabled}


@router.put("/{slug}/trust")
async def trust_extension(
    slug: str, body: ExtensionTrustBody, user: CurrentUser, db: DBWriteSession
) -> dict[str, Any]:
    ext_settings = await read_extension_settings(db, user.id)
    trusted = set(ext_settings.trusted_connectors)
    if body.trusted:
        trusted.add(slug)
    else:
        trusted.discard(slug)
    await update_extension_settings(
        db, user.id, ExtensionSettingsUpdate(trusted_connectors=sorted(trusted))
    )
    return {"slug": slug, "trusted": body.trusted}


@router.delete("/{slug}")
async def delete_extension(slug: str, user: CurrentUser, db: DBWriteSession) -> dict[str, Any]:
    """Delete a user-installed extension/plugin, its copied files, and keychain credentials."""
    row = (
        await db.execute(
            select(InstalledExtension).where(
                InstalledExtension.user_id == user.id, InstalledExtension.slug == slug
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(message="삭제할 수 있는 확장을 찾지 못했습니다.")

    # Remember deleted discovered slug so auto-discovery doesn't immediately re-propose it
    ext_settings = await read_extension_settings(db, user.id)
    dismissed = set(ext_settings.dismissed_discoveries)
    trusted = set(ext_settings.trusted_connectors)
    trusted.discard(slug)
    if row.source == "discovered":
        dismissed.add(slug)

    # Clean up plugin children files & secrets
    children = (
        (
            await db.execute(
                select(InstalledExtension).where(
                    InstalledExtension.user_id == user.id,
                    InstalledExtension.parent_plugin_id == row.id,
                )
            )
        )
        .scalars()
        .all()
    )
    for ch in children:
        trusted.discard(ch.slug)
        delete_connector_secrets(ch.slug, user_id=user.id)
        shutil.rmtree(_user_extensions_dir(user.id) / "skills" / ch.slug, ignore_errors=True)

    delete_connector_secrets(slug, user_id=user.id)
    shutil.rmtree(_user_extensions_dir(user.id) / "skills" / slug, ignore_errors=True)
    await db.delete(row)
    await update_extension_settings(
        db,
        user.id,
        ExtensionSettingsUpdate(
            trusted_connectors=sorted(trusted),
            dismissed_discoveries=sorted(dismissed),
        ),
    )
    deleted_slugs = [slug, *[ch.slug for ch in children]]
    await db.flush()
    return {"deleted": True, "deleted_slugs": deleted_slugs}


@router.put("/{slug}/secrets")
async def put_extension_secrets(
    slug: str, body: ExtensionSecretsBody, _: ValidAPIKey
) -> dict[str, Any]:
    """Desktop-only endpoint: receives decrypted keychain secrets from Electron main process."""
    set_connector_secrets(slug, body.values)
    return {"slug": slug, "configured_keys": sorted(body.values.keys())}


@router.delete("/{slug}/secrets")
async def remove_extension_secrets(slug: str, _: ValidAPIKey) -> dict[str, bool]:
    delete_connector_secrets(slug)
    return {"removed": True}


@router.post("/{slug}/configure")
async def configure_extension_secrets_browser(
    slug: str, body: ExtensionSecretsBody, user: CurrentUser, db: DBWriteSession
) -> dict[str, Any]:
    """Store connector config values in memory for this session (desktop app persists in keychain)."""
    row = (
        await db.execute(
            select(InstalledExtension).where(
                InstalledExtension.user_id == user.id,
                InstalledExtension.slug == slug,
                InstalledExtension.kind == "connector",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(message="연결을 찾을 수 없습니다.")
    if len(body.values) > 64 or any(
        not k.strip() or len(k) > 128 or len(v) > 8192 for k, v in body.values.items()
    ):
        raise BadRequestError(message="설정 키 또는 값의 길이가 허용 범위를 넘었습니다.")
    existing = get_connector_secrets(slug, user_id=user.id)
    existing.update(body.values)
    set_connector_secrets(slug, existing, user_id=user.id)
    row.auth_state = "ready"
    await db.flush()
    return {"slug": slug, "auth_state": row.auth_state}


class FolderPluginImportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder_path: str = Field(min_length=1, max_length=1024)
    commit: bool = False


@router.post("/import-plugin-folder")
async def import_plugin_from_folder(
    body: FolderPluginImportBody, user: CurrentUser, db: DBWriteSession
) -> dict[str, Any]:
    """Inspect or commit a plugin / standalone SKILL.md from a local folder path (B3)."""
    preview = inspect_plugin_folder(Path(body.folder_path))
    if body.commit:
        await _commit_plugin_preview(db, user.id, preview)
    return _plugin_preview_summary(preview, committed=body.commit)


@router.post("/{slug}/probe")
async def probe_connector(slug: str, user: CurrentUser, db: DBWriteSession) -> dict[str, Any]:
    """Re-probe an installed MCP connector to refresh its tool list or recover from error (B3/A11)."""
    row = (
        await db.execute(
            select(InstalledExtension).where(
                InstalledExtension.user_id == user.id,
                InstalledExtension.slug == slug,
                InstalledExtension.kind == "connector",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(message="연결을 찾을 수 없습니다.")
    secrets_map = get_connector_secrets(slug, user_id=user.id)
    required_env = json.loads(row.env_keys_json or "[]")
    if any(not secrets_map.get(k) for k in required_env):
        row.auth_state = "config_needed"
        await db.flush()
        return {"slug": slug, "auth_state": row.auth_state, "tools": []}
    if row.transport == "stdio" and row.command_json:
        cmd = json.loads(row.command_json)
        res = await probe_stdio_mcp(cmd, extra_secrets=secrets_map)
    elif row.endpoint_url:
        bearer = secrets_map.get("BEARER_TOKEN") or secrets_map.get("API_KEY")
        auth_headers = {"Authorization": f"Bearer {bearer}"} if bearer else None
        res = await probe_http_mcp(row.endpoint_url, auth_headers=auth_headers)
    else:
        raise BadRequestError(message="이 연결의 실행 명령이나 주소를 확인할 수 없습니다.")
    if res.auth_state == "ready":
        row.tools_json = json.dumps(res.tools, ensure_ascii=False)
        row.auth_state = "ready"
        await db.flush()
        return {"slug": slug, "auth_state": "ready", "tools": res.tools}
    row.auth_state = res.auth_state
    await db.flush()
    return {
        "slug": slug,
        "auth_state": row.auth_state,
        "tools": json.loads(row.tools_json or "[]"),
        "error": res.error or "연결 응답 없음",
    }


@router.post("/{slug}/relogin")
async def relogin_connector(slug: str, user: CurrentUser, db: DBWriteSession) -> dict[str, Any]:
    """Re-authenticate a remote MCP connector and re-probe its tool list (B3)."""
    row = (
        await db.execute(
            select(InstalledExtension).where(
                InstalledExtension.user_id == user.id,
                InstalledExtension.slug == slug,
                InstalledExtension.kind == "connector",
            )
        )
    ).scalar_one_or_none()
    if row is None or row.transport != "http" or not row.endpoint_url:
        raise NotFoundError(message="원격 연결을 찾을 수 없습니다.")
    secrets_map = get_connector_secrets(slug, user_id=user.id)
    bearer = secrets_map.get("BEARER_TOKEN") or secrets_map.get("API_KEY")
    auth_headers = {"Authorization": f"Bearer {bearer}"} if bearer else None
    res = await probe_http_mcp(row.endpoint_url, auth_headers=auth_headers)
    if res.auth_state == "ready":
        row.tools_json = json.dumps(res.tools, ensure_ascii=False)
        row.auth_state = "ready"
    else:
        row.auth_state = res.auth_state
    await db.flush()
    return {
        "slug": slug,
        "auth_state": row.auth_state,
        "tools": json.loads(row.tools_json or "[]"),
        "error": res.error,
    }
