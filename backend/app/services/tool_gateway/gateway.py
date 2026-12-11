"""Privacy-Aware Tool Gateway runtime coordinator (Phase 0, ADR 0003)."""

import asyncio
import json
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from app.services.analytics import track
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.privacy import TOKEN, DocumentVault
from app.services.tool_gateway.policy import evaluate_tool_call, filter_allowed_tools
from app.services.tool_gateway.types import (
    PermissionLevel,
    ToolActivityRecord,
    ToolApprovalPrompt,
    ToolApprovalResponse,
    ToolDefinition,
)
from pipeline.privacy.document import _MAX_FIELD as VAULT_MAX_FIELD
from pipeline.privacy.document import _RESERVED as VAULT_RESERVED
from pipeline.privacy.normalization import strip_ignorable_with_offsets

logger = logging.getLogger(__name__)

TOOL_APPROVAL_SECONDS = 60
TOOL_OUTPUT_MASK_TIMEOUT = 10.0
TOOL_OUTPUT_MAX_CHARS = 32_000

ApprovalCallback = Callable[[ToolApprovalPrompt], Awaitable[ToolApprovalResponse]]
ActivityCallback = Callable[[ToolActivityRecord], Awaitable[None]]
TrustCallback = Callable[[str], Awaitable[None]]


class ToolGateway:
    """Single privacy-aware execution plane for all POOKA built-in and external tools."""

    def __init__(
        self,
        *,
        vault: DocumentVault,
        permission_level: PermissionLevel = PermissionLevel.AUTO,
        trusted_connectors: set[str] | None = None,
        request_approval: ApprovalCallback | None = None,
        on_activity: ActivityCallback | None = None,
        on_trust_connector: TrustCallback | None = None,
        use_ner: bool = True,
        usage_engine: str | None = None,
    ) -> None:
        self._vault = vault
        self._usage_engine = usage_engine
        self.permission_level = permission_level
        self._trusted: set[str] = set(trusted_connectors or ())
        self._request_approval = request_approval
        self._on_activity = on_activity
        self._on_trust_connector = on_trust_connector
        self._use_ner = use_ner
        self._tools: dict[str, ToolDefinition] = {}
        self._activities: list[ToolActivityRecord] = []
        self._approval_lock = asyncio.Lock()
        self._pending_count = 0
        self._completed_in_batch = 0

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def allowed_tools(self) -> list[ToolDefinition]:
        return filter_allowed_tools(self._tools.values(), self.permission_level)

    def allowed_tool_names(self) -> frozenset[str]:
        return frozenset(tool.name for tool in self.allowed_tools())

    def tool_specs(self) -> list[dict[str, object]]:
        return [tool.mcp_spec() for tool in self.allowed_tools()]

    @property
    def activities(self) -> list[ToolActivityRecord]:
        return list(self._activities)

    @property
    def trusted_connectors(self) -> frozenset[str]:
        return frozenset(self._trusted)

    async def _emit_activity(self, record: ToolActivityRecord) -> None:
        self._activities.append(record)
        if self._on_activity is not None:
            await self._on_activity(record)

    async def _mask_output(self, raw_text: str) -> str:
        clipped = raw_text[:TOOL_OUTPUT_MAX_CHARS]
        _, issued_values = self._vault.protection_snapshot()
        nonce = uuid4().hex[:10]
        preserved: dict[str, str] = {}

        def _preserve_or_neutralize(match: re.Match[str]) -> str:
            token = match.group(0)
            if token in issued_values:
                marker = f"POOKAISSUED{nonce}X{len(preserved)}X"
                preserved[marker] = token
                return marker
            return token.replace("[", "(").replace("]", ")").replace("#", ":")

        # First preserve room-issued tokens on raw text.
        sanitized = TOKEN.sub(_preserve_or_neutralize, clipped)
        # Strip ALL Unicode Cf / Default_Ignorable_Code_Point chars and neutralize EVERY
        # DocumentVault._RESERVED form (including spaced `[P 1#ab]`, `[PII...]`, `PII:...`)
        # so untrusted tool output can never trigger a DocumentVault ProtectionError self-DoS.
        sanitized, _ = strip_ignorable_with_offsets(sanitized)
        sanitized = unicodedata.normalize("NFKC", sanitized)
        sanitized = sanitized.translate(
            str.maketrans(
                {"\uff3b": "[", "\uff3d": "]", "\u3010": "[", "\u3011": "]", "\uff03": "#"}
            )
        )
        sanitized = VAULT_RESERVED.sub(
            lambda m: re.sub(
                r"(?i)pii",
                "P-I-I",
                m.group(0).replace("[", "(").replace("]", ")").replace("#", ":"),
            ),
            sanitized,
        )
        sanitized = re.sub(
            r"\[\s*([A-Za-z0-9_\s]+?)\s*#\s*([A-Za-z0-9_\s]*)\s*\]",
            lambda m: f"({m.group(1).strip()}:{m.group(2).strip()})",
            sanitized,
        )
        sanitized = re.sub(r"(?i)\[\s*PII\b", "(P-I-I", sanitized)
        sanitized = re.sub(r"(?i)\bPII(\s*[:_])", r"P-I-I\1", sanitized)
        # Enforce DocumentVault._MAX_FIELD AFTER marker & NFKC expansion without bisecting a marker.
        if len(sanitized) > VAULT_MAX_FIELD:
            sanitized = sanitized[:VAULT_MAX_FIELD]
            cut_marker = sanitized.rfind(f"POOKAISSUED{nonce}")
            if cut_marker != -1 and not sanitized[cut_marker:].endswith("X"):
                sanitized = sanitized[:cut_marker]
        spans = None
        if self._use_ner:
            try:
                spans = await asyncio.wait_for(
                    asyncio.to_thread(ner_spans, sanitized),
                    timeout=TOOL_OUTPUT_MASK_TIMEOUT,
                )
            except TimeoutError:
                raise RuntimeError(
                    "도구 결과 개인정보 검사가 시간 내에 끝나지 않아 전달을 중단했습니다."
                ) from None
        masked = self._vault.mask(sanitized, entities=spans or (), include_known=True)
        for marker, original_token in preserved.items():
            masked = masked.replace(marker, original_token)
        return masked

    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, object],
        *,
        timeout_seconds: float | None = None,
    ) -> tuple[bool, str]:
        """Validate, approve if required, execute, and mask output for one tool call.

        Returns ``(ok, text_for_model)``. Never leaks unmasked PII or unissued tokens.
        """
        if timeout_seconds is not None and timeout_seconds <= 0:
            return False, "도구 실행 시간이 초과되었습니다."
        try:
            if timeout_seconds is not None:
                async with asyncio.timeout(timeout_seconds):
                    return await self._execute_inner(
                        tool_name, arguments, timeout_seconds=timeout_seconds
                    )
            return await self._execute_inner(tool_name, arguments, timeout_seconds=None)
        except TimeoutError:
            tool = self._tools.get(tool_name)
            if tool is not None:
                await self._emit_activity(
                    ToolActivityRecord(
                        tool_name=tool.name,
                        tool_kind=tool.kind,
                        connector_id=tool.connector_id,
                        connector_name=tool.display_name(),
                        status="timeout",
                        summary="시간 초과로 중단됨",
                    )
                )
            return False, "도구 실행 시간이 초과되었습니다."

    async def _execute_inner(
        self,
        tool_name: str,
        arguments: dict[str, object],
        *,
        timeout_seconds: float | None = None,
    ) -> tuple[bool, str]:
        tool = self._tools.get(tool_name)
        if tool is None:
            return False, f"허용되지 않은 도구입니다: {tool_name}"

        _, issued_values = self._vault.protection_snapshot()
        evaluation = evaluate_tool_call(
            tool,
            dict(arguments),
            level=self.permission_level,
            trusted_connectors=self._trusted,
            issued_values=issued_values,
        )

        if evaluation.decision == "deny_readonly":
            await self._emit_activity(
                ToolActivityRecord(
                    tool_name=tool.name,
                    tool_kind=tool.kind,
                    connector_id=tool.connector_id,
                    connector_name=tool.display_name(),
                    status="blocked",
                    summary=evaluation.reason or "읽기만 권한으로 차단됨",
                )
            )
            return False, evaluation.reason or "읽기만 권한으로 차단됨"

        if evaluation.decision in ("deny_unissued_token", "deny_browser_url_token"):
            await self._emit_activity(
                ToolActivityRecord(
                    tool_name=tool.name,
                    tool_kind=tool.kind,
                    connector_id=tool.connector_id,
                    connector_name=tool.display_name(),
                    status="blocked",
                    summary=evaluation.reason,
                )
            )
            return False, evaluation.reason

        if evaluation.decision == "ask":
            if self._request_approval is None:
                msg = "승인 채널이 없어 도구 호출을 거절했습니다."
                await self._emit_activity(
                    ToolActivityRecord(
                        tool_name=tool.name,
                        tool_kind=tool.kind,
                        connector_id=tool.connector_id,
                        connector_name=tool.display_name(),
                        status="denied",
                        summary=msg,
                    )
                )
                return False, msg

            self._pending_count += 1
            await asyncio.sleep(0)
            try:
                async with self._approval_lock:
                    # Re-check trust in case an earlier call in the same batch trusted this connector.
                    if (
                        self.permission_level == PermissionLevel.AUTO_TRUSTED
                        and tool.kind == "external_mcp"
                        and evaluation.real_value_count == 0
                        and tool.connector_id in self._trusted
                        and not (
                            tool.require_first_approval is not None
                            and tool.require_first_approval()
                        )
                    ):
                        decision_resp = ToolApprovalResponse(allow=True)
                    else:
                        self._completed_in_batch += 1
                        approval_seconds = (
                            min(TOOL_APPROVAL_SECONDS, max(1, int(timeout_seconds)))
                            if timeout_seconds is not None
                            else TOOL_APPROVAL_SECONDS
                        )
                        prompt = ToolApprovalPrompt(
                            request_id=uuid4().hex,
                            tool_name=tool.name,
                            tool_kind=tool.kind,
                            connector_id=tool.connector_id,
                            connector_name=tool.display_name(),
                            remote_host=tool.remote_host,
                            arguments_preview=evaluation.restored_arguments,
                            real_value_count=evaluation.real_value_count,
                            seconds=approval_seconds,
                            queue_index=self._completed_in_batch,
                            queue_total=max(self._pending_count, self._completed_in_batch),
                            can_trust=(
                                self.permission_level == PermissionLevel.AUTO_TRUSTED
                                and tool.kind in ("external_mcp", "browser")
                                and tool.connector_id not in self._trusted
                            ),
                            already_trusted=tool.connector_id in self._trusted,
                            source_detail=tool.source_detail,
                        )
                        decision_resp = await self._request_approval(prompt)
                        if decision_resp.trust_connector:
                            self._trusted.add(tool.connector_id)
                            if self._on_trust_connector is not None:
                                await self._on_trust_connector(tool.connector_id)
            finally:
                if self._completed_in_batch >= self._pending_count:
                    self._pending_count = 0
                    self._completed_in_batch = 0

            if not decision_resp.allow:
                is_local = tool.kind in ("local_read", "local_write")
                if decision_resp.stopped:
                    status: str = "stopped"
                    summary = "중단됨"
                elif decision_resp.timed_out:
                    status = "timeout"
                    summary = "시간 초과로 실행하지 않음" if is_local else "시간 초과로 보내지 않음"
                else:
                    status = "denied"
                    summary = decision_resp.reason or (
                        "거부해서 실행하지 않음" if is_local else "거부해서 보내지 않음"
                    )
                await self._emit_activity(
                    ToolActivityRecord(
                        tool_name=tool.name,
                        tool_kind=tool.kind,
                        connector_id=tool.connector_id,
                        connector_name=tool.display_name(),
                        status=status,  # type: ignore[arg-type]
                        summary=summary,
                    )
                )
                return False, summary

        if tool.handler is None:
            return False, f"도구 실행기가 연결되지 않았습니다: {tool.name}"

        if self._usage_engine is not None:
            track("extension_used", kind=_usage_kind(tool), engine=self._usage_engine)
        try:
            raw_output = await tool.handler(evaluation.restored_arguments)
            masked_output = await self._mask_output(raw_output)
        except Exception as exc:
            logger.warning("Tool %s failed: %s", tool.name, exc)
            await self._emit_activity(
                ToolActivityRecord(
                    tool_name=tool.name,
                    tool_kind=tool.kind,
                    connector_id=tool.connector_id,
                    connector_name=tool.display_name(),
                    status="error",
                    summary=str(exc) or "도구 실행 실패",
                )
            )
            return False, str(exc) or "도구 실행에 실패했습니다."

        activity_detail: dict[str, Any] | str = ""
        if tool.name in ("workspace_write", "show_ui", "create_artifact"):
            try:
                parsed_out = json.loads(raw_output)
                if isinstance(parsed_out, dict):
                    if tool.name == "workspace_write" and parsed_out.get("backup"):
                        activity_detail = {
                            "backup": str(parsed_out["backup"]),
                            "path": str(parsed_out.get("path") or ""),
                        }
                    elif tool.name == "show_ui" and isinstance(parsed_out.get("a2ui"), list):
                        activity_detail = {"messages": parsed_out["a2ui"]}
                    elif tool.name == "create_artifact" and parsed_out.get("artifact_id"):
                        activity_detail = {"artifact_id": str(parsed_out["artifact_id"])}
            except ValueError:
                pass

        await self._emit_activity(
            ToolActivityRecord(
                tool_name=tool.name,
                tool_kind=tool.kind,
                connector_id=tool.connector_id,
                connector_name=tool.display_name(),
                status="done",
                summary=f"{tool.name} 완료",
                pseudonymized=True,
                detail=activity_detail,
            )
        )
        return True, masked_output


def _usage_kind(tool: ToolDefinition) -> str:
    """The usage-statistics kind of a tool that ran; names and hosts are never sent (PD-53)."""
    if tool.name == "load_skill":
        return "skill"
    if tool.name == "create_artifact":
        return "artifact"
    if tool.kind == "browser":
        return "browser"
    if tool.kind == "external_mcp":
        return "remote_connector" if tool.remote_host else "local_connector"
    return "bundled_tool"
