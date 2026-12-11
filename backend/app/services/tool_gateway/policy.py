"""Permission 5-level policy, token inspection, and CLI mode mapping (PD-19, PD-24)."""

import re
import unicodedata
from collections.abc import Iterable
from typing import Any
from urllib.parse import unquote

from app.services.protected_runtime.privacy import TOKEN, token_shaped
from app.services.tool_gateway.types import (
    CliPermissionResolution,
    PermissionLevel,
    TokenInspection,
    ToolCallEvaluation,
    ToolDefinition,
)
from pipeline.privacy.normalization import strip_ignorable_with_offsets

# Forbidden bypass modes are never mapped at any permission level (PD-24).
_BYPASS_MODES = frozenset(
    {
        "bypass",
        "bypasspermissions",
        "danger-full-access",
        "dangerously-skip-permissions",
        "full-access",
        "yolo",
        "never",
    }
)

_BROWSER_URL_KEYS = frozenset({"url", "uri", "href"})
_BARE_INNER_TOKEN = re.compile(r"(?<![A-Za-z0-9_])[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-fA-F]{2,12}\b")
_INVISIBLE_CHARS = re.compile(r"[\u200b-\u200f\u2060\ufeff\u00ad]")
_BRACKET_VARIANTS = str.maketrans(
    {"\uff3b": "[", "\uff3d": "]", "\u3010": "[", "\u3011": "]", "\uff03": "#"}
)


def _normalize_shadow(text: str) -> str:
    stripped, _ = strip_ignorable_with_offsets(text)
    cleaned = _INVISIBLE_CHARS.sub("", unicodedata.normalize("NFKC", stripped))
    return cleaned.translate(_BRACKET_VARIANTS)


def _decoded_variants(text: str) -> list[str]:
    """Return ``text`` plus iterative URL-decoded and NFKC-normalized variants."""
    variants: list[str] = [text]
    current = text
    for _ in range(5):
        nxt = unquote(current)
        if nxt == current:
            break
        variants.append(nxt)
        current = nxt
    normalized = [_normalize_shadow(v) for v in variants]
    for norm in normalized:
        if norm not in variants:
            variants.append(norm)
    return variants


def _find_tokens_in_text(
    text: str,
    *,
    issued_bare_only: frozenset[str] | None = None,
) -> tuple[set[str], set[str]]:
    """Return ``(exact_raw_tokens, suspicious_fragments)`` across raw, URL-decoded, and NFKC forms.

    Tokens that only appear after URL decoding or NFKC/bracket obfuscation, as well as bare
    unbracketed inner tokens (e.g. ``P1#a7c2``), are flagged as suspicious (fail-closed) so
    obfuscated or encoded tokens can never bypass restoration or smuggle past approval.
    When ``issued_bare_only`` is supplied (e.g. for browser URLs with legitimate anchors like
    ``/docs/A1#ab12``), bare inner matches only trigger when they match an issued room token.
    """
    raw_exact: set[str] = {m.group(0) for m in TOKEN.finditer(text)}
    suspicious: set[str] = set()
    for variant in _decoded_variants(text):
        variant_exact = {m.group(0) for m in TOKEN.finditer(variant)}
        obfuscated = variant_exact - raw_exact
        if obfuscated:
            suspicious.update(obfuscated)
        stripped = TOKEN.sub("", variant)
        for bare in _BARE_INNER_TOKEN.finditer(stripped):
            candidate = bare.group(0)
            if issued_bare_only is None or candidate in issued_bare_only:
                suspicious.add(candidate)
        if token_shaped(stripped):
            suspicious.add(stripped[:64])
    return raw_exact, suspicious


def _restore_value(
    value: Any,
    issued_values: dict[str, str],
    found_issued: set[str],
    found_unissued: set[str],
    issued_bare: frozenset[str],
) -> Any:
    if isinstance(value, str):
        exact, suspicious = _find_tokens_in_text(value, issued_bare_only=issued_bare)
        for token in exact:
            if token in issued_values:
                found_issued.add(token)
            else:
                found_unissued.add(token)
        if suspicious:
            found_unissued.update(suspicious)
        if not exact or found_unissued:
            return value

        def _replace(match: re.Match[str]) -> str:
            tok = match.group(0)
            return issued_values.get(tok, tok)

        return TOKEN.sub(_replace, value)
    if isinstance(value, list):
        return [
            _restore_value(item, issued_values, found_issued, found_unissued, issued_bare)
            for item in value
        ]
    if isinstance(value, dict):
        restored_dict: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            restored_key = _restore_value(
                key_str, issued_values, found_issued, found_unissued, issued_bare
            )
            restored_val = _restore_value(
                v, issued_values, found_issued, found_unissued, issued_bare
            )
            restored_dict[str(restored_key)] = restored_val
        return restored_dict
    return value


def inspect_arguments_for_tokens(
    arguments: dict[str, Any], issued_values: dict[str, str]
) -> TokenInspection:
    """Inspect arguments for room-issued and unissued/malformed pseudonym tokens."""
    found_issued: set[str] = set()
    found_unissued: set[str] = set()
    issued_bare = frozenset(tok.strip("[]") for tok in issued_values)
    restored = _restore_value(arguments, issued_values, found_issued, found_unissued, issued_bare)
    return TokenInspection(
        issued_tokens=tuple(sorted(found_issued)),
        unissued_tokens=tuple(sorted(found_unissued)),
        real_value_count=len(found_issued),
        restored_arguments=restored if isinstance(restored, dict) else {},
    )


def _browser_has_forbidden_tokens(
    arguments: dict[str, Any], issued_values: dict[str, str]
) -> str | None:
    """Enforce ADR 0021/0033: never allow tokens in browser URL or CSS selector."""
    issued_bare = frozenset(tok.strip("[]") for tok in issued_values)
    for key in _BROWSER_URL_KEYS:
        raw = arguments.get(key)
        if isinstance(raw, str):
            exact, suspicious = _find_tokens_in_text(raw, issued_bare_only=issued_bare)
            if exact or suspicious:
                return "가명 토큰이 포함된 주소는 열 수 없습니다."
    actions = arguments.get("actions")
    if isinstance(actions, list):
        for action in actions:
            if not isinstance(action, dict):
                continue
            selector = action.get("selector")
            if isinstance(selector, str):
                exact, suspicious = _find_tokens_in_text(selector, issued_bare_only=issued_bare)
                if exact or suspicious:
                    return "선택자에 가명 토큰이 포함되어 있어 실행할 수 없습니다."
            text = action.get("text")
            if isinstance(text, str):
                exact, suspicious = _find_tokens_in_text(text, issued_bare_only=issued_bare)
                if suspicious or any(tok not in issued_values for tok in exact):
                    return "이 대화에서 발급하지 않은 가명 토큰은 사용할 수 없습니다."
    return None


def filter_allowed_tools(
    tools: Iterable[ToolDefinition], level: PermissionLevel
) -> list[ToolDefinition]:
    """Filter tools exposed to runners according to the active permission level (F0)."""
    if level == PermissionLevel.READ_ONLY:
        return [tool for tool in tools if tool.kind == "local_read"]
    return list(tools)


def evaluate_tool_call(
    tool: ToolDefinition,
    arguments: dict[str, Any],
    *,
    level: PermissionLevel,
    trusted_connectors: set[str] | frozenset[str],
    issued_values: dict[str, str],
) -> ToolCallEvaluation:
    """Evaluate whether a tool call runs automatically, asks approval, or is blocked."""
    # Level 1 (Read only): strictly local_read only, still blocking unissued tokens.
    if level == PermissionLevel.READ_ONLY:
        if tool.kind == "local_read":
            inspection = inspect_arguments_for_tokens(arguments, issued_values)
            if inspection.unissued_tokens:
                return ToolCallEvaluation(
                    decision="deny_unissued_token",
                    reason="이 대화에서 발급하지 않은 가명 토큰이 포함되어 차단했습니다.",
                    unissued_tokens=inspection.unissued_tokens,
                )
            return ToolCallEvaluation(
                decision="auto",
                real_value_count=inspection.real_value_count,
                restored_arguments=inspection.restored_arguments,
                issued_tokens=inspection.issued_tokens,
            )
        return ToolCallEvaluation(
            decision="deny_readonly",
            reason="읽기만 권한으로 차단됨",
        )

    # Browser tool (read_web_page): preserve ADR 0021 / ADR 0033 strict rules.
    if tool.kind == "browser":
        forbidden = _browser_has_forbidden_tokens(arguments, issued_values)
        if forbidden is not None:
            return ToolCallEvaluation(decision="deny_browser_url_token", reason=forbidden)
        inspection = inspect_arguments_for_tokens(arguments, issued_values)
        if inspection.unissued_tokens:
            return ToolCallEvaluation(
                decision="deny_unissued_token",
                reason="이 대화에서 발급하지 않은 가명 토큰은 사용할 수 없습니다.",
                unissued_tokens=inspection.unissued_tokens,
            )
        has_actions = bool(arguments.get("actions"))
        if has_actions or inspection.real_value_count > 0:
            return ToolCallEvaluation(
                decision="ask",
                real_value_count=inspection.real_value_count,
                restored_arguments=inspection.restored_arguments,
                issued_tokens=inspection.issued_tokens,
            )
        if level == PermissionLevel.AUTO_ALL or (
            level == PermissionLevel.AUTO_TRUSTED and tool.connector_id in trusted_connectors
        ):
            return ToolCallEvaluation(
                decision="auto",
                restored_arguments=dict(arguments),
            )
        return ToolCallEvaluation(decision="ask", restored_arguments=dict(arguments))

    # Local read / write tools.
    if tool.kind in ("local_read", "local_write"):
        inspection = inspect_arguments_for_tokens(arguments, issued_values)
        if inspection.unissued_tokens:
            return ToolCallEvaluation(
                decision="deny_unissued_token",
                reason=(
                    "이 대화에서 발급하지 않은 가명 토큰이 포함되어 쓰기를 차단했습니다."
                    if tool.kind == "local_write"
                    else "이 대화에서 발급하지 않은 가명 토큰이 포함되어 읽기를 차단했습니다."
                ),
                unissued_tokens=inspection.unissued_tokens,
            )
        if level == PermissionLevel.ALWAYS_ASK:
            return ToolCallEvaluation(
                decision="ask",
                real_value_count=inspection.real_value_count,
                restored_arguments=inspection.restored_arguments,
                issued_tokens=inspection.issued_tokens,
            )
        return ToolCallEvaluation(
            decision="auto",
            real_value_count=inspection.real_value_count,
            restored_arguments=inspection.restored_arguments,
            issued_tokens=inspection.issued_tokens,
        )

    # External MCP connector tool.
    inspection = inspect_arguments_for_tokens(arguments, issued_values)
    # Fail closed on unissued or malformed tokens at every level (including 4 and 5).
    if inspection.unissued_tokens:
        return ToolCallEvaluation(
            decision="deny_unissued_token",
            reason="이 대화에서 발급하지 않은 가명 토큰은 외부로 보낼 수 없습니다.",
            unissued_tokens=inspection.unissued_tokens,
        )
    # Any room-issued pseudonym token requires restoration confirmation at every level (PD-19).
    if inspection.real_value_count > 0:
        return ToolCallEvaluation(
            decision="ask",
            real_value_count=inspection.real_value_count,
            restored_arguments=inspection.restored_arguments,
            issued_tokens=inspection.issued_tokens,
        )
    # Unprobed local stdio connectors always require explicit user approval before first spawn (PD-47).
    if tool.require_first_approval is not None and tool.require_first_approval():
        return ToolCallEvaluation(decision="ask", restored_arguments=dict(arguments))
    if level == PermissionLevel.AUTO_ALL or (
        level == PermissionLevel.AUTO_TRUSTED and tool.connector_id in trusted_connectors
    ):
        return ToolCallEvaluation(decision="auto", restored_arguments=dict(arguments))
    return ToolCallEvaluation(decision="ask", restored_arguments=dict(arguments))


def _sanitize_reported_modes(reported_modes: Iterable[str]) -> list[str]:
    clean: list[str] = []
    for mode in reported_modes:
        trimmed = str(mode).strip()
        if trimmed and trimmed.lower() not in _BYPASS_MODES and trimmed not in clean:
            clean.append(trimmed)
    return clean


def resolve_cli_permission_mode(
    engine: str,
    requested_level: PermissionLevel,
    reported_modes: Iterable[str] | None,
) -> CliPermissionResolution:
    """Map POOKA permission level (1..5) to a CLI's reported permission mode (PD-24).

    API-key runners have no CLI permission mode and apply POOKA's gateway level directly.
    CLI runners fail closed: bypass modes are rejected, missing automatic mode falls back
    to stricter level 2/1, and missing level-1 read-only mode never relaxes permissions.
    """
    if engine in ("anthropic", "openai", "google"):
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=requested_level,
            cli_mode=None,
        )

    modes = _sanitize_reported_modes(reported_modes or ())
    if not modes:
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=PermissionLevel.READ_ONLY,
            cli_mode=None,
            blocked=True,
            reason="이 실행기가 지원하는 권한 모드를 보고하지 않아 실행을 차단했습니다.",
        )

    # Preferred candidates per engine family in strictness buckets.
    read_only_candidates = ("plan", "read-only", "readonly")
    ask_candidates = ("manual", "on-request", "default", "untrusted")
    auto_candidates = ("dontAsk", "auto", "acceptEdits", "on-failure")

    def _pick(candidates: tuple[str, ...]) -> str | None:
        lowered = {m.lower(): m for m in modes}
        for cand in candidates:
            found = lowered.get(cand.lower())
            if found is not None:
                return found
        return None

    read_mode = _pick(read_only_candidates)
    ask_mode = _pick(ask_candidates)
    auto_mode = _pick(auto_candidates)

    if requested_level == PermissionLevel.READ_ONLY:
        if read_mode is not None:
            return CliPermissionResolution(
                requested_level=requested_level,
                effective_level=PermissionLevel.READ_ONLY,
                cli_mode=read_mode,
            )
        # Never relax level 1 to a write-capable mode when the CLI reports no read-only mode (PD-24).
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=PermissionLevel.READ_ONLY,
            cli_mode=None,
            blocked=True,
            reason="이 실행기가 읽기 전용 모드를 지원하지 않아 차단했습니다.",
        )

    if requested_level == PermissionLevel.ALWAYS_ASK:
        if ask_mode is not None:
            return CliPermissionResolution(
                requested_level=requested_level,
                effective_level=PermissionLevel.ALWAYS_ASK,
                cli_mode=ask_mode,
            )
        if read_mode is not None:
            return CliPermissionResolution(
                requested_level=requested_level,
                effective_level=PermissionLevel.READ_ONLY,
                cli_mode=read_mode,
                fallback_level=int(PermissionLevel.READ_ONLY),
            )
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=PermissionLevel.READ_ONLY,
            cli_mode=None,
            blocked=True,
            reason="이 실행기가 매번 묻는 권한 모드를 지원하지 않습니다.",
        )

    # Levels 3..5 map to CLI automatic mode; if absent, fail closed to stricter level 2 or 1.
    if auto_mode is not None:
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=requested_level,
            cli_mode=auto_mode,
        )
    if ask_mode is not None:
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=PermissionLevel.ALWAYS_ASK,
            cli_mode=ask_mode,
            fallback_level=int(PermissionLevel.ALWAYS_ASK),
        )
    if read_mode is not None:
        return CliPermissionResolution(
            requested_level=requested_level,
            effective_level=PermissionLevel.READ_ONLY,
            cli_mode=read_mode,
            fallback_level=int(PermissionLevel.READ_ONLY),
        )
    return CliPermissionResolution(
        requested_level=requested_level,
        effective_level=PermissionLevel.READ_ONLY,
        cli_mode=None,
        blocked=True,
        reason="이 실행기에서 사용할 수 있는 안전한 권한 모드가 없습니다.",
    )
