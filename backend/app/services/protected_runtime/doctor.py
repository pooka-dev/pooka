"""Local CLI diagnostics. Never launch login or send a test prompt."""

import asyncio
import json
import os
import shutil
import tempfile
from typing import Literal

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.services.protected_runtime.connection import LocalModelConfig, loopback
from app.services.protected_runtime.engines import connection, read_json
from app.services.protected_runtime.isolated_claude import supported_binary
from app.services.protected_runtime.privacy import ProtectionError

_CATALOG = {
    "codex": ("Codex CLI", "codex", "https://developers.openai.com/codex/cli/"),
    "claude": ("Claude Code", "claude", "https://code.claude.com/docs/en/setup"),
    "gemini": ("Gemini CLI", "gemini", "https://geminicli.com/docs/get-started/installation/"),
    "ego-lite": ("ego lite", "ego-browser", "https://lite.ego.app/"),
}


class RuntimeInfo(BaseModel):
    id: str
    label: str
    installed: bool
    auth: Literal["unknown", "not_required", "not_configured", "configured"] = "unknown"
    protected: bool = False
    available: bool = False
    location: Literal["local", "external"]
    install_url: str | None = None
    detail: str
    model: str | None = None
    protocol: Literal["ready", "unsupported", "unknown"] = "unknown"


class DoctorReport(BaseModel):
    runtimes: list[RuntimeInfo]
    priorities: dict[str, list[str]]


def cli_environment() -> dict[str, str]:
    # Existing CLI account credentials are managed by the CLI. Do not inherit
    # the application's provider keys, database settings or desktop session token.
    allowed = (
        "HOME",
        "USERPROFILE",
        "PATH",
        "SystemRoot",
        "SYSTEMROOT",
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
    )
    return {key: os.environ[key] for key in allowed if key in os.environ}


async def _probe(binary: str, *args: str) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="pooka-doctor-") as cwd:
        proc = await asyncio.create_subprocess_exec(
            binary,
            *args,
            cwd=cwd,
            env=cli_environment(),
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


async def _cli(engine: str) -> RuntimeInfo:
    label, command, url = _CATALOG[engine]
    path = shutil.which(command)
    base = RuntimeInfo(
        id=engine,
        label=label,
        installed=bool(path),
        location="local" if engine == "ego-lite" else "external",
        install_url=url,
        detail="명령을 찾을 수 없습니다.",
    )
    if not path:
        return base
    base.detail = "설치됨 · 보호 문서 실행의 파일·네트워크 경계 미검증"
    if engine == "ego-lite":
        base.detail = "브라우저 CLI 설치됨 · 사이트 로그인은 수집 시 확인"
        base.auth = "not_required"
        base.available = True
        return base
    try:
        if engine == "codex":
            _, help_text = await _probe(path, "app-server", "--help")
            if "stdio://" not in help_text:
                base.protocol = "unsupported"
                return base
            base.protocol = "ready"
            code, msg = await _probe(path, "login", "status")
            if code == 0 and "logged in" in msg.lower():
                base.auth = "configured"
            elif "not logged in" in msg.lower():
                base.auth = "not_configured"
        elif engine == "claude":
            _, help_text = await _probe(path, "--help")
            if any(
                flag not in help_text
                for flag in (
                    "--tools",
                    "--strict-mcp-config",
                    "--no-session-persistence",
                    "--setting-sources",
                )
            ):
                base.protocol = "unsupported"
                return base
            base.protocol = "ready"
            _, msg = await _probe(path, "auth", "status")
            status = json.loads(msg)
            if isinstance(status.get("loggedIn"), bool):
                base.auth = "configured" if status["loggedIn"] else "not_configured"
        base.available = base.protocol == "ready" and base.auth == "configured"
        return base
    except (OSError, TimeoutError, ValueError, TypeError, AttributeError):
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


async def discover(local_model: LocalModelConfig | None = None) -> list[RuntimeInfo]:
    local, *executables = await asyncio.gather(
        _local(local_model), *(_cli(name) for name in _CATALOG)
    )
    ready = bool(settings.DOCUMENT_EXTERNAL_MODEL and settings.OPENAI_API_KEY)
    managed = RuntimeInfo(
        id="managed",
        label="OpenAI · 앱 관리",
        installed=ready,
        auth="configured" if ready else "not_configured",
        protected=True,
        available=ready,
        protocol="ready",
        location="external",
        model=settings.DOCUMENT_EXTERNAL_MODEL or None,
        detail="전송 승인 필요 · 계정 상태는 실제 요청 시 확인"
        if ready
        else "DOCUMENT_EXTERNAL_MODEL과 OpenAI 인증 설정이 필요합니다.",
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
    return [local, *executables, managed, *isolated, company]
