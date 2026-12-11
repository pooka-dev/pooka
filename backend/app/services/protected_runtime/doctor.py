"""Local CLI diagnostics. Never launch login or send a test prompt; sign-in lives in cli_account."""

import asyncio
import base64
import json
import os
import platform
import re
import shutil
import tempfile
from pathlib import Path
from typing import Literal, cast, get_args

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ExternalServiceError
from app.schemas.runtime import API_ENGINES, ApiEngine, CliEffort, CliEngine
from app.services.monitoring import chrome
from app.services.protected_runtime import api_runners, runner_accounts
from app.services.protected_runtime.chat_models import CLI_MODELS
from app.services.protected_runtime.cli import CliRequest
from app.services.protected_runtime.connection import LocalModelConfig, loopback
from app.services.protected_runtime.engines import connection, managed_model_ready, read_json
from app.services.protected_runtime.executables import resolve_cli
from app.services.protected_runtime.installers import InstallTarget, install_command
from app.services.protected_runtime.isolated_claude import supported_binary
from app.services.protected_runtime.privacy import ProtectionError
from pipeline.runtime import LocalCliError, agy_acp_ready, cli_environment
from pipeline.runtime.agy_acp import ACP_FLAGS
from pipeline.runtime.cli import codex_efforts, codex_supports_fast, discover_cli_models

# Live input and the page tool need the stream-json control protocol measured on 2.1.332.
# Later stable releases qualify while their --help still lists, as options, everything that path sends.
_CLAUDE_LIVE_INPUT_MINIMUM = (2, 1, 332)
_CLAUDE_LIVE_INPUT_OPTIONS = (
    "--input-format",
    "--disallowedTools",
    "--mcp-config",
    "--strict-mcp-config",
    "--no-chrome",
    "--include-partial-messages",
    "--permission-mode",
)
_HELP_OPTION = re.compile(r"^ {2}(?:-\w, )?(--[\w-]+)(?:, (--[\w-]+))?", re.MULTILINE)


def _help_options(help_text: str) -> dict[str, str]:
    """Each option named on its own `--help` line, with its whitespace-collapsed description."""
    matches = list(_HELP_OPTION.finditer(help_text))
    options: dict[str, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(help_text)
        block = " ".join(help_text[match.start() : end].split())
        for name in match.groups():
            if name:
                options[name] = block
    return options


_REPORTED_MODES_CACHE: dict[tuple[str, str], list[str]] = {}


def cached_reported_permission_modes(engine: str, binary: str) -> list[str] | None:
    """Return cached non-bypass CLI permission modes observed during doctor/check_cli."""
    key = (engine, str(Path(binary).resolve())) if binary else (engine, "")
    modes = _REPORTED_MODES_CACHE.get(key)
    if modes is not None:
        return list(modes)
    modes = _REPORTED_MODES_CACHE.get((engine, binary))
    return list(modes) if modes is not None else None


def _claude_permission_modes(help_text: str) -> list[str]:
    """Extract non-bypass permission modes Claude Code reports in `--permission-mode` help."""
    options = _help_options(help_text)
    block = options.get("--permission-mode", "")
    if not block:
        return []
    reported: list[str] = []
    for candidate in ("plan", "manual", "dontAsk", "auto", "acceptEdits", "default"):
        if f'"{candidate}"' in block or f"'{candidate}'" in block or f" {candidate}" in block:
            reported.append(candidate)
    return reported


def _claude_live_input_protocol(version: str, help_text: str) -> bool:
    # _probe merges stderr, so a warning line may sit beside the version line.
    match = re.search(r"^(\d+)\.(\d+)\.(\d+)(?: \(Claude Code\))?$", version, re.MULTILINE)
    if not match or tuple(map(int, match.groups())) < _CLAUDE_LIVE_INPUT_MINIMUM:
        return False
    options = _help_options(help_text)
    if any(flag not in options for flag in _CLAUDE_LIVE_INPUT_OPTIONS):
        return False
    if '"manual"' not in options["--permission-mode"]:
        return False
    # Newer releases route prompts with --permission-prompts; the host must stay the default.
    # 2.1.339 lists --permission-prompt-tool only inside this description, as the host's route.
    if prompts := options.get("--permission-prompts"):
        return 'default: "host"' in prompts and bool(
            re.search(r"--permission-prompt-tool(?![\w-])", prompts)
        )
    return "--permission-prompt-tool" in options


_CATALOG = {
    "claude": ("Claude Code", "claude", "https://code.claude.com/docs/en/setup"),
    "codex": ("Codex CLI", "codex", "https://developers.openai.com/codex/cli/"),
    "agy": ("Antigravity CLI", "agy", "https://antigravity.google/"),
    "chrome": ("Google Chrome", "chrome", "https://www.google.com/chrome/"),
    "ego-lite": ("ego lite", "ego-browser", "https://lite.ego.app/"),
}


class RuntimeModel(BaseModel):
    id: str
    label: str
    description: str | None = None
    efforts: list[str]
    default_effort: str | None = None
    default: bool = False
    fast: bool = False


async def _model_catalog(engine: CliEngine, executable: str) -> list[RuntimeModel]:
    async with asyncio.timeout(8):
        rows = await discover_cli_models(engine, executable)
    models = []
    seen = set()
    for row in rows:
        efforts: object
        if engine == "codex":
            key = row.get("model")
            efforts = codex_efforts(row)
            default = row.get("isDefault") is True
            default_effort = row.get("defaultReasoningEffort")
        elif engine == "agy":
            key = row.get("model")
            efforts = row.get("efforts")
            default = key == CLI_MODELS["agy"]
            default_effort = "medium"
        else:
            value = row.get("value")
            key = row.get("resolvedModel", value) if value != "default" else value
            if key != "default" and not (isinstance(key, str) and key.startswith("claude-")):
                continue
            efforts = row.get("supportedEffortLevels")
            default = key == "default"
            default_effort = row.get("defaultEffort")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", key):
            continue
        allowed = get_args(CliEffort)
        levels = (
            list(dict.fromkeys(level for level in efforts if level in allowed))
            if isinstance(efforts, list)
            else []
        )
        if not levels or key in seen:
            continue
        seen.add(key)
        label = row.get("displayName")
        description = row.get("description")
        models.append(
            RuntimeModel(
                id=key,
                label=label[:160] if isinstance(label, str) and label else key,
                description=description[:400] if isinstance(description, str) else None,
                efforts=levels,
                default=default,
                default_effort=default_effort if default_effort in levels else None,
                fast=engine == "codex" and codex_supports_fast(row),
            )
        )
    if not models:
        raise LocalCliError("설치된 실행기에서 사용할 수 있는 모델을 확인하지 못했습니다.")
    return models


class RuntimeAccount(BaseModel):
    """Who the runner is signed in as. Shown on this device only; never logged or exported."""

    source: Literal["system", "added"] = "system"
    # The added account's id and name; empty for the system default.
    id: str | None = None
    label: str | None = None
    email: str | None = None
    plan: str | None = None
    method: str | None = None


def _clean(value: object) -> str | None:
    return value.strip()[:200] if isinstance(value, str) and value.strip() else None


def claude_account(status: dict) -> RuntimeAccount:
    return RuntimeAccount(
        email=_clean(status.get("email")),
        plan=_clean(status.get("subscriptionType")) or _clean(status.get("planTier")),
        method=_clean(status.get("authMethod")),
    )


def codex_account(home: Path) -> RuntimeAccount | None:
    """Keep only the email, plan and login mode from Codex's auth.json; nothing else leaves this function."""
    try:
        data = json.loads((home / "auth.json").read_text(encoding="utf8"))
        method = _clean(data.get("auth_mode"))
        id_token = (data.get("tokens") or {}).get("id_token")
        if not isinstance(id_token, str) or id_token.count(".") != 2:
            return RuntimeAccount(method=method)
        payload = id_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        auth = claims.get("https://api.openai.com/auth") or {}
        return RuntimeAccount(
            email=_clean(claims.get("email")),
            plan=_clean(auth.get("chatgpt_plan_type")) if isinstance(auth, dict) else None,
            method=method,
        )
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def codex_home() -> Path | None:
    # The same environment the runner is launched with decides which auth.json Codex reads.
    environment = cli_environment("codex")
    configured = environment.get("CODEX_HOME")
    if configured:
        # Codex neither expands `~` nor resolves relative paths against our working directory.
        return Path(configured) if Path(configured).is_absolute() else None
    if os.name == "nt":
        return Path.home() / ".codex"  # Codex uses the user profile on Windows, not HOME
    return Path(environment.get("HOME") or Path.home()) / ".codex"


def _with_active(engine: str, account: RuntimeAccount | None) -> RuntimeAccount | None:
    listed, active = runner_accounts.accounts(engine)
    chosen = next((a for a in listed if a.id == active), None)
    # A vanished folder runs on the system default, so the label must not claim otherwise.
    if chosen is None or not runner_accounts.home(chosen).is_dir():
        return account
    base = account or RuntimeAccount()
    return base.model_copy(update={"source": "added", "id": chosen.id, "label": chosen.label})


async def account_identity(engine: str, folder: Path) -> RuntimeAccount | None:
    """Who an added account's folder is signed in as, or None when it is not signed in."""
    if engine == "codex":
        account = codex_account(folder)
        return account if account and (account.email or account.method) else None
    path = resolve_cli("claude")
    if not path:
        return None
    try:
        code, msg = await _probe(path, "auth", "status", engine="claude", home=str(folder))
        status = json.loads(msg)
    except (OSError, TimeoutError, ValueError):
        return None
    if (
        code
        or status.get("loggedIn") is not True
        or status.get("authMethod") != "claude.ai"
        or status.get("apiProvider") != "firstParty"
    ):
        return None
    return claude_account(status)


class RuntimeInfo(BaseModel):
    id: str
    label: str
    installed: bool
    auth: Literal["unknown", "not_required", "not_configured", "configured"] = "unknown"
    protected: bool = False
    available: bool = False
    location: Literal["local", "external"]
    install_url: str | None = None
    # The vendor's official one-line installer for this device's OS, shown for copying.
    install_command: str | None = None
    detail: str
    model: str | None = None
    protocol: Literal["ready", "unsupported", "unknown"] = "unknown"
    live_input: bool = False
    # POOKA's approval-gated page tool for this runner.
    page_tool: bool = False
    # Whether this runner supports POOKA's multi-tool extension gateway (PD-08, PD-14).
    multi_tool: bool = False
    # Safe (non-bypass) CLI permission modes reported by this runner (PD-24).
    reported_permission_modes: list[str] = Field(default_factory=list)
    version: str | None = None
    models: list[RuntimeModel] = Field(default_factory=list)
    legacy_model: str | None = None
    # The default model the user chose for this runner; `model` follows it while it is listed.
    saved_model: str | None = None
    account: RuntimeAccount | None = None


class DesktopRelease(BaseModel):
    app_version: str
    veilkit_version: str
    platform: str
    architecture: str
    os_version: str
    storage_revision: str | None


class DoctorReport(BaseModel):
    runtimes: list[RuntimeInfo]
    priorities: dict[str, list[str]]
    desktop: DesktopRelease | None = Field(default=None, exclude_if=lambda value: value is None)


async def desktop_release(db: AsyncSession) -> DesktopRelease | None:
    manifest = os.environ.get("POOKA_DESKTOP_RELEASE_MANIFEST")
    if not manifest:
        return None
    try:
        release = json.loads(Path(manifest).read_text(encoding="utf8"))
        app_version = release["app_version"]
        veilkit_version = release["veilkit_version"]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not isinstance(app_version, str) or not isinstance(veilkit_version, str):
        return None
    return DesktopRelease(
        app_version=app_version,
        veilkit_version=veilkit_version,
        platform=platform.system(),
        architecture=platform.machine(),
        os_version=platform.mac_ver()[0] or platform.version(),
        storage_revision=await db.scalar(text("SELECT version_num FROM alembic_version")),
    )


async def _probe(
    binary: str, *args: str, engine: str | None = None, home: str | None = None
) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="pooka-doctor-") as cwd:
        proc = await asyncio.create_subprocess_exec(
            binary,
            *args,
            cwd=cwd,
            env=cli_environment(engine, home=home),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        assert proc.stdout is not None
        try:
            async with asyncio.timeout(3):
                data = bytearray()
                while chunk := await proc.stdout.read(1024):
                    data.extend(chunk)
                    if len(data) > 32768:
                        raise ValueError
                code = await proc.wait()
                return code, data.decode(errors="replace")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()


_agy_acp: set[tuple[str, str | None]] = set()


async def _agy_page_tool(path: str, version: str | None) -> bool:
    """The page tool needs `agy acp` with the measured flags and `initialize` capabilities."""
    key = path, version
    if key in _agy_acp:
        return True
    _, help_text = await _probe(path, "acp", "--help", engine="agy")
    # Only a confirmed check is kept; a failed one (a slow start, say) is tried again next time.
    if all(flag in help_text for flag in ACP_FLAGS) and await agy_acp_ready(path):
        _agy_acp.add(key)
        return True
    return False


async def _cli(
    engine: str, *, executable: str | None = None, probe_catalog: bool = True
) -> RuntimeInfo:
    label, command, url = _CATALOG[engine]
    if engine == "chrome":
        installed = bool(chrome.executable())
        return RuntimeInfo(
            id=engine,
            label=label,
            installed=installed,
            available=installed,
            location="local",
            auth="not_required",
            install_url=url,
            detail="Chrome 업무 프로필" if installed else "Chrome 설치 필요",
        )
    installable = engine in CLI_MODELS or engine == "ego-lite"
    path = executable or (resolve_cli(command) if installable else shutil.which(command))
    command_line = install_command(cast(InstallTarget, engine)) if installable else None
    base = RuntimeInfo(
        id=engine,
        label=label,
        installed=bool(path),
        location="local" if engine == "ego-lite" else "external",
        install_url=url,
        install_command=command_line,
        model=CLI_MODELS.get(engine),
        legacy_model=CLI_MODELS.get(engine),
        detail=(
            f"{label}가 설치되어 있지 않습니다. 터미널에서 설치를 누르거나 설치 명령을 실행한 뒤 다시 점검하세요."
            if engine in CLI_MODELS
            else "ego lite가 설치되어 있지 않습니다. 터미널에서 설치한 뒤 ego lite 첫 설정을 마치고 다시 점검하세요."
            if command_line
            else "ego lite가 설치되어 있지 않습니다. 공식 안내에서 내려받아 첫 설정을 마친 뒤 다시 점검하세요."
        ),
    )
    if not path:
        return base
    base.detail = "설치됨 · 보호 문서 실행의 파일·네트워크 경계 미검증"
    if engine == "ego-lite":
        base.auth = "not_required"
        # --version answers without starting the browser, and catches a link left by an update.
        try:
            code, output = await _probe(path, "--version", engine=engine)
        except (OSError, TimeoutError, ValueError):
            code, output = 1, ""
        match = re.search(r"ego-browser\s+(\d+(?:\.\d+)+)", output)
        if code or not match:
            base.detail = "ego-browser를 실행하지 못했습니다. ego lite를 다시 설치하거나 업데이트한 뒤 다시 점검하세요."
            return base
        base.version = match.group(1)
        base.detail = "브라우저 CLI 설치됨 · 사이트 로그인은 수집 시 확인"
        base.available = True
        return base
    try:
        code, version = await _probe(path, "--version", engine=engine)
        match = re.search(r"\b\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?\b", version)
        if not code and match:
            base.version = match.group(0)
        if engine == "codex":
            _, help_text = await _probe(path, "app-server", "--help", engine=engine)
            if "stdio://" not in help_text:
                base.protocol = "unsupported"
                base.detail = (
                    "CLI 프로토콜이 호환되지 않습니다. 공식 CLI를 최신 버전으로 업데이트하세요."
                )
                return base
            base.protocol = "ready"
            # Dynamic tools were measured on 0.172.0; older app servers run without the page tool.
            release = re.match(r"(\d+)\.(\d+)\.(\d+)", base.version or "")
            base.page_tool = bool(release) and tuple(map(int, release.groups())) >= (0, 172, 0)
            base.multi_tool = base.page_tool
            base.reported_permission_modes = ["read-only", "on-request", "auto"]
            code, msg = await _probe(path, "login", "status", engine=engine)
            if code or "logged in using chatgpt" not in msg.lower():
                base.auth = "not_configured"
                base.account = _with_active("codex", None)
                base.detail = (
                    "Codex 계정 연결이 필요합니다. 연결을 눌러 ChatGPT 계정으로 로그인하세요."
                )
                return base
            base.auth = "configured"
            home = codex_home()
            base.account = _with_active("codex", codex_account(home) if home else None)
        elif engine == "agy":
            _, help_text = await _probe(path, "--help", engine=engine)
            if any(
                flag not in help_text
                for flag in (
                    "--output-format",
                    "--settings",
                    "--effort",
                    "--disable-slash-commands",
                    "--print-timeout",
                )
            ):
                base.protocol = "unsupported"
                base.detail = (
                    "CLI 프로토콜이 호환되지 않습니다. 공식 CLI를 최신 버전으로 업데이트하세요."
                )
                return base
            base.protocol = "ready"
            base.page_tool = await _agy_page_tool(path, base.version)
            base.multi_tool = base.page_tool
            base.reported_permission_modes = ["default"] if base.page_tool else []
            # `agy models` is the only sign-in check; it also lists the models.
            try:
                base.models = await _model_catalog("agy", path)
            except (LocalCliError, TimeoutError):
                base.auth = "not_configured"
                base.detail = "Antigravity CLI 계정 연결이 필요합니다. 연결을 눌러 Google 계정으로 로그인하세요."
                return base
            base.auth = "configured"
            base.model = next((model.id for model in base.models if model.default), None)
        elif engine == "claude":
            match = re.search(r"\b(\d+)\.(\d+)\.(\d+)\b", version)
            if code or not match or tuple(map(int, match.groups())) < (2, 1, 280):
                base.protocol = "unsupported"
                base.detail = (
                    "Claude Opus 5.5를 사용하려면 Claude Code 2.1.280 이상으로 업데이트하세요."
                )
                return base
            _, help_text = await _probe(path, "--help", engine=engine)
            if any(
                flag not in help_text
                for flag in (
                    "--tools",
                    "--effort",
                    "--model",
                    "--strict-mcp-config",
                    "--no-session-persistence",
                    "--setting-sources",
                    "--append-system-prompt",
                )
            ):
                base.protocol = "unsupported"
                base.detail = (
                    "CLI 프로토콜이 호환되지 않습니다. 공식 CLI를 최신 버전으로 업데이트하세요."
                )
                return base
            base.protocol = "ready"
            # PD-14: enable Claude Code multi-tool path on supported desktop OSes (macOS & Windows).
            base.live_input = platform.system() in (
                "Darwin",
                "Windows",
            ) and _claude_live_input_protocol(version, help_text)
            base.page_tool = base.live_input
            base.multi_tool = base.live_input
            base.reported_permission_modes = _claude_permission_modes(help_text)
            _, msg = await _probe(path, "auth", "status", engine=engine)
            status = json.loads(msg)
            if (
                status.get("loggedIn") is True
                and status.get("authMethod") == "claude.ai"
                and status.get("apiProvider") == "firstParty"
            ):
                base.auth = "configured"
                base.account = _with_active("claude", claude_account(status))
            else:
                base.auth = "not_configured"
                base.account = _with_active("claude", None)
                base.detail = "Claude Code 계정 연결이 필요합니다. 연결을 눌러 Claude 구독 계정으로 로그인하세요."
        if base.protocol == "ready" and path:
            resolved_path = str(Path(path).resolve())
            _REPORTED_MODES_CACHE[(engine, resolved_path)] = list(base.reported_permission_modes)
            _REPORTED_MODES_CACHE[(engine, path)] = list(base.reported_permission_modes)
        if probe_catalog and base.auth == "configured" and engine in {"codex", "claude"}:
            base.models = await _model_catalog(engine, path)
            base.model = next((model.id for model in base.models if model.default), None)
        base.available = base.protocol == "ready" and base.auth == "configured"
        if base.available:
            base.detail = "사용자 CLI 계정 · 일반 텍스트 채팅"
        return base
    except LocalCliError as exc:
        base.detail = (
            str(exc)
            or "CLI 계정과 모델 목록을 읽을 수 없습니다. 실행기를 업데이트하고 다시 확인하세요."
        )
        return base
    except (OSError, TimeoutError, ValueError, TypeError, AttributeError, KeyError):
        base.detail = "CLI 상태를 확인할 수 없습니다. 설치 버전과 계정 연결을 점검하세요."
        return base


async def _local(cfg: LocalModelConfig | None = None) -> RuntimeInfo:
    cfg = cfg or LocalModelConfig(
        base_url=settings.DOCUMENT_LOCAL_BASE_URL, model=settings.DOCUMENT_LOCAL_MODEL
    )
    model = cfg.model
    status = RuntimeInfo(
        id="local",
        label="로컬 모델",
        installed=False,
        auth="not_required",
        protected=True,
        location="local",
        model=model or None,
        install_url="https://ollama.com/download",
        detail="DOCUMENT_LOCAL_MODEL 설정이 필요합니다.",
    )
    if not model:
        return status
    try:
        async with (
            asyncio.timeout(2.0),
            httpx.AsyncClient(trust_env=False, timeout=1.5, follow_redirects=False) as client,
        ):
            result = await read_json(client, "GET", loopback(cfg.base_url) + "/models")
        status.installed = True
        status.available = any(row.get("id") == model for row in result["data"])
        status.protocol = "ready"
        status.detail = (
            "기기 내 모델 준비됨" if status.available else "설정한 모델이 서버 목록에 없습니다."
        )
    except (
        httpx.HTTPError,
        TimeoutError,
        ProtectionError,
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
    ):
        status.detail = "루프백 모델 목록에 연결할 수 없습니다."
    return status


async def _api(engine: ApiEngine) -> RuntimeInfo:
    provider = api_runners.PROVIDERS[engine]
    models = await api_runners.available_models(engine)
    status = api_runners.key_status(engine)
    ready = status.connected and not status.rejected
    if ready:
        detail = f"연결됨 · ••••{status.hint} · 이 기기 → {provider.host}"
    elif status.rejected:
        detail = f"{provider.label}가 ••••{status.hint} 키를 거부했습니다. 연결을 해제하고 새 키로 연결하세요."
    else:
        detail = "API 키 연결 필요"
    return RuntimeInfo(
        id=engine,
        label=provider.label,
        installed=status.connected,
        auth="configured" if ready else "not_configured",
        available=ready,
        location="external",
        install_url=provider.console_url,
        protocol="ready" if ready else "unknown",
        page_tool=ready,
        multi_tool=ready,
        # Without a saved choice the newest listed model is the default.
        model=models[0] if ready else None,
        models=[
            RuntimeModel(
                id=model_id,
                label=model_id,
                efforts=list(api_runners.API_EFFORTS),
                default_effort="medium",
                default=index == 0,
            )
            for index, model_id in enumerate(models)
        ]
        if ready
        else [],
        detail=detail,
    )


def _apply_default_models(runtimes: list[RuntimeInfo], saved: dict[str, str]) -> None:
    for runtime in runtimes:
        choice = saved.get(runtime.id)
        if choice is None:
            continue
        runtime.saved_model = choice
        if any(model.id == choice for model in runtime.models):
            runtime.model = choice


async def discover(
    local_model: LocalModelConfig | None = None, default_models: dict[str, str] | None = None
) -> list[RuntimeInfo]:
    local, *executables = await asyncio.gather(
        _local(local_model),
        *(_cli(name) for name in _CATALOG),
        *(_api(name) for name in API_ENGINES),
    )
    _apply_default_models(executables, default_models or {})
    ready = managed_model_ready()
    managed = RuntimeInfo(
        id="managed",
        label="OpenAI · 앱 관리",
        installed=ready,
        auth="configured" if ready else "not_configured",
        protected=True,
        available=ready,
        protocol="ready",
        location="external",
        model=CLI_MODELS["codex"],
        detail="전송 승인 필요 · 계정 상태는 실제 요청 시 확인"
        if ready
        else f"보호 문서 전용 설정에서 {CLI_MODELS['codex']}와 OpenAI 인증을 확인하세요.",
    )
    verified = await asyncio.to_thread(supported_binary) is not None
    isolated = [
        RuntimeInfo(
            id=f"claude-{upstream.id}",
            label=f"Claude Code · {upstream.label}",
            installed=verified,
            auth="not_required" if upstream.id == "local" else upstream.auth,
            protected=verified,
            available=verified and upstream.available,
            location=upstream.location,
            model=upstream.model,
            install_url=_CATALOG["claude"][2],
            protocol="ready" if verified else "unsupported",
            detail=("전용 임시 프로필 · 구독 미사용 · " + upstream.detail)
            if verified
            else "검증된 macOS arm64/CLI 조합 필요",
        )
        for upstream in (local, managed)
    ]
    try:
        endpoint, company_model, _ = connection("company", True)
        company_ready = True
    except ProtectionError:
        endpoint, company_model, company_ready = "", None, False
    company = RuntimeInfo(
        id="company",
        label="사내 모델",
        installed=company_ready,
        protected=True,
        available=company_ready,
        auth="configured" if company_ready and settings.DOCUMENT_COMPANY_API_KEY else "unknown",
        protocol="ready" if company_ready else "unknown",
        location="external",
        model=company_model,
        detail=("전송 승인 필요 · " + endpoint)
        if company_ready
        else "사내 HTTPS 모델 주소와 모델 ID 설정이 필요합니다.",
    )
    return [*executables, local, managed, *isolated, company]


async def _check_api(engine: ApiEngine, request: CliRequest) -> str:
    if not api_runners.connected(engine):
        raise ExternalServiceError(
            message=f"{api_runners.PROVIDERS[engine].label} 키를 먼저 연결하세요."
        )
    # PD-08 opens tools/extensions on API-key runners; live input and Fast remain unsupported (ADR 0028).
    if request.fast or request.live_input:
        raise ExternalServiceError(
            message="API 키 실행기는 Fast 속도와 실행 중 추가 입력을 지원하지 않습니다."
        )
    models = await api_runners.available_models(engine)
    # Without a chosen model the runner uses the first listed one, so that one is checked.
    if request.effort not in api_runners.API_EFFORTS or (request.model or models[0]) not in models:
        raise ExternalServiceError(message="모델, 노력 수준 또는 속도를 다시 선택하세요.")
    return engine


async def check_cli(request: CliRequest) -> str:
    engine = request.engine
    if engine == "anthropic" or engine == "openai" or engine == "google":
        return await _check_api(engine, request)
    path = resolve_cli(engine)
    if not path:
        raise ExternalServiceError(message="공식 CLI를 설치하고 pooka를 다시 여세요.")
    state = await _cli(request.engine, executable=path, probe_catalog=False)
    if not state.available:
        raise ExternalServiceError(message=state.detail)
    if request.fast and (request.engine != "codex" or request.model is None):
        raise ExternalServiceError(message="Fast 속도를 지원하는 Codex 모델을 선택하세요.")
    # Antigravity runs the app's default model when none is chosen, so that pair is checked too.
    model_id = request.model or (CLI_MODELS["agy"] if request.engine == "agy" else None)
    if model_id is not None:
        try:
            # The Antigravity check already listed its models to confirm the sign-in.
            models = state.models or await _model_catalog(engine, path)
        except (LocalCliError, OSError, TimeoutError, ValueError) as exc:
            raise ExternalServiceError(message="실행기의 모델 목록을 확인할 수 없습니다.") from exc
        if not any(
            model.id == model_id
            and request.effort in model.efforts
            and (not request.fast or model.fast)
            for model in models
        ):
            raise ExternalServiceError(message="모델, 노력 수준 또는 속도를 다시 선택하세요.")
    if request.page_tool and (request.engine not in {"codex", "agy"} or not state.page_tool):
        raise ExternalServiceError(
            message="이 실행기 버전에서는 페이지 읽기 도구를 사용할 수 없습니다."
        )
    if request.live_input and not state.live_input:
        raise ExternalServiceError(
            message="이 실행기와 플랫폼에서는 실행 중 입력을 사용할 수 없습니다."
        )
    return str(Path(path).resolve())
