"""Tests for the Phase 0 Privacy-Aware Tool Gateway (PD-19, PD-24)."""

import asyncio
from typing import Any

import pytest

from app.services.protected_runtime.privacy import DocumentVault
from app.services.tool_gateway import (
    PermissionLevel,
    ToolApprovalPrompt,
    ToolApprovalResponse,
    ToolDefinition,
    ToolGateway,
    evaluate_tool_call,
    filter_allowed_tools,
    resolve_cli_permission_mode,
)


def _tool(kind: str, name: str = "demo_tool", connector_id: str = "conn-1") -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description="demo",
        input_schema={"type": "object", "properties": {"q": {"type": "string"}}},
        kind=kind,  # type: ignore[arg-type]
        connector_id=connector_id,
        connector_name="Demo Connector",
        remote_host="api.example.com" if kind == "external_mcp" else None,
    )


def test_level1_read_only_filters_and_blocks_all_non_local_read():
    tools = [
        _tool("local_read", "read_file"),
        _tool("local_write", "write_file"),
        _tool("browser", "read_web_page", "pooka-browser"),
        _tool("external_mcp", "notion_search", "notion"),
    ]
    allowed = filter_allowed_tools(tools, PermissionLevel.READ_ONLY)
    assert [t.name for t in allowed] == ["read_file"]

    for t in tools:
        verdict = evaluate_tool_call(
            t,
            {"q": "hello"},
            level=PermissionLevel.READ_ONLY,
            trusted_connectors={"notion", "pooka-browser"},
            issued_values={},
        )
        if t.kind == "local_read":
            assert verdict.decision == "auto"
        else:
            assert verdict.decision == "deny_readonly"


def test_five_level_permission_matrix_without_tokens():
    local_r = _tool("local_read", "r")
    local_w = _tool("local_write", "w")
    browser = _tool("browser", "read_web_page", "pooka-browser")
    ext_trusted = _tool("external_mcp", "n", "notion")
    ext_untrusted = _tool("external_mcp", "s", "slack")
    trusted = {"notion", "pooka-browser"}

    # Level 2: always ask
    for t in (local_r, local_w, browser, ext_trusted, ext_untrusted):
        assert (
            evaluate_tool_call(
                t,
                {"q": "ok"},
                level=PermissionLevel.ALWAYS_ASK,
                trusted_connectors=trusted,
                issued_values={},
            ).decision
            == "ask"
        )

    # Level 3 (default auto): local auto, browser & external ask
    assert (
        evaluate_tool_call(
            local_r,
            {"q": "ok"},
            level=PermissionLevel.AUTO,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "auto"
    )
    assert (
        evaluate_tool_call(
            local_w,
            {"q": "ok"},
            level=PermissionLevel.AUTO,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "auto"
    )
    assert (
        evaluate_tool_call(
            browser,
            {"url": "https://example.com"},
            level=PermissionLevel.AUTO,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "ask"
    )
    assert (
        evaluate_tool_call(
            ext_trusted,
            {"q": "ok"},
            level=PermissionLevel.AUTO,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "ask"
    )

    # Level 4: trusted external & trusted action-free browser auto; untrusted asks
    assert (
        evaluate_tool_call(
            ext_trusted,
            {"q": "ok"},
            level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "auto"
    )
    assert (
        evaluate_tool_call(
            ext_untrusted,
            {"q": "ok"},
            level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "ask"
    )
    assert (
        evaluate_tool_call(
            browser,
            {"url": "https://example.com"},
            level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "auto"
    )
    assert (
        evaluate_tool_call(
            browser,
            {"url": "https://example.com", "actions": [{"type": "click", "text": "Next"}]},
            level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "ask"
    )

    # Level 5: all external without tokens auto; browser with actions still asks
    assert (
        evaluate_tool_call(
            ext_untrusted,
            {"q": "ok"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors=set(),
            issued_values={},
        ).decision
        == "auto"
    )
    assert (
        evaluate_tool_call(
            browser,
            {"url": "https://example.com", "actions": [{"type": "click", "text": "Submit"}]},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors=trusted,
            issued_values={},
        ).decision
        == "ask"
    )


def test_external_mcp_tokens_always_require_confirmation_and_block_unissued_even_at_level5():
    vault = DocumentVault({"김철수": "PER"})
    with vault:
        masked = vault.mask("담당자 김철수 확인")
        _, issued = vault.protection_snapshot()
        token = next(iter(issued))
        assert token in masked

        ext = _tool("external_mcp", "send_msg", "slack")
        # Issued token forces ask even at Level 5 and restores preview arguments
        verdict = evaluate_tool_call(
            ext,
            {"body": f"안녕하세요 {token}"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert verdict.decision == "ask"
        assert verdict.real_value_count == 1
        assert verdict.restored_arguments["body"] == "안녕하세요 김철수"

        # Unissued or malformed token is immediately blocked even at Level 5
        fake_verdict = evaluate_tool_call(
            ext,
            {"body": "가짜 [P9#deadbeef] 전달"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert fake_verdict.decision == "deny_unissued_token"

        malformed = evaluate_tool_call(
            ext,
            {"body": "조각 [P1# 전달"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert malformed.decision == "deny_unissued_token"


def test_browser_rejects_tokens_in_url_and_selector_at_all_levels():
    vault = DocumentVault({"김철수": "PER"})
    with vault:
        vault.mask("김철수")
        _, issued = vault.protection_snapshot()
        token = next(iter(issued))
        browser = _tool("browser", "read_web_page", "pooka-browser")

        v_url = evaluate_tool_call(
            browser,
            {"url": f"https://example.com/u/{token}"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"pooka-browser"},
            issued_values=issued,
        )
        assert v_url.decision == "deny_browser_url_token"

        v_sel = evaluate_tool_call(
            browser,
            {
                "url": "https://example.com",
                "actions": [{"type": "click", "selector": f"[data-user='{token}']"}],
            },
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"pooka-browser"},
            issued_values=issued,
        )
        assert v_sel.decision == "deny_browser_url_token"


def test_cli_permission_mode_mapping_is_fail_closed():
    # Bypass modes must never be selected at any level
    res = resolve_cli_permission_mode(
        "claude", PermissionLevel.AUTO_ALL, ["bypassPermissions", "danger-full-access", "yolo"]
    )
    assert res.blocked is True
    assert res.cli_mode is None

    # Level 1 must never relax if no read-only mode is reported
    res_ro = resolve_cli_permission_mode("claude", PermissionLevel.READ_ONLY, ["auto", "default"])
    assert res_ro.blocked is True
    assert res_ro.effective_level == PermissionLevel.READ_ONLY

    # Level 3 falls back cleanly to level 2 when automatic mode is unavailable
    res_fb = resolve_cli_permission_mode("claude", PermissionLevel.AUTO, ["default", "plan"])
    assert res_fb.blocked is False
    assert res_fb.effective_level == PermissionLevel.ALWAYS_ASK
    assert res_fb.fallback_level == int(PermissionLevel.ALWAYS_ASK)
    assert res_fb.cli_mode == "default"

    # Level 3 maps to auto/dontAsk when reported
    res_auto = resolve_cli_permission_mode(
        "claude", PermissionLevel.AUTO, ["plan", "default", "auto"]
    )
    assert res_auto.blocked is False
    assert res_auto.effective_level == PermissionLevel.AUTO
    assert res_auto.cli_mode == "auto"

    # API key runners bypass CLI mode resolution
    res_api = resolve_cli_permission_mode("anthropic", PermissionLevel.AUTO_TRUSTED, None)
    assert res_api.blocked is False
    assert res_api.effective_level == PermissionLevel.AUTO_TRUSTED
    assert res_api.cli_mode is None


@pytest.mark.anyio
async def test_gateway_sequential_approval_queue_batch_trust_and_output_masking():
    vault = DocumentVault({"김철수": "PER"})
    prompts: list[ToolApprovalPrompt] = []
    trusted_saved: list[str] = []

    async def approve(prompt: ToolApprovalPrompt) -> ToolApprovalResponse:
        prompts.append(prompt)
        await asyncio.sleep(0.01)
        # Trust connector on the first prompt so the second token-free call auto-runs!
        return ToolApprovalResponse(allow=True, trust_connector=True)

    async def on_trust(connector_id: str) -> None:
        trusted_saved.append(connector_id)

    async def handler(args: dict[str, Any]) -> str:
        return f"조회 완료: 담당자 김철수, query={args.get('q')}"

    with vault:
        gateway = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.AUTO_TRUSTED,
            request_approval=approve,
            on_trust_connector=on_trust,
            use_ner=False,
        )
        gateway.register(
            ToolDefinition(
                name="notion_search",
                description="Search Notion",
                input_schema={"type": "object", "properties": {"q": {"type": "string"}}},
                kind="external_mcp",
                connector_id="notion",
                connector_name="Notion",
                remote_host="mcp.notion.com",
                handler=handler,
            )
        )

        # Fire two concurrent external calls; first prompts and trusts, second auto-runs
        res1, res2 = await asyncio.gather(
            gateway.execute("notion_search", {"q": "Q1"}),
            gateway.execute("notion_search", {"q": "Q2"}),
        )
        assert res1[0] is True and res2[0] is True
        assert "김철수" not in res1[1] and "[P1#" in res1[1]
        assert "김철수" not in res2[1] and "[P1#" in res2[1]
        assert len(prompts) == 1
        assert prompts[0].queue_index == 1 and prompts[0].queue_total == 2
        assert trusted_saved == ["notion"]


def test_dict_key_tokens_bare_inner_double_encoded_and_local_read_are_blocked():
    vault = DocumentVault({"김철수": "PER"})
    with vault:
        vault.mask("김철수")
        _, issued = vault.protection_snapshot()
        token = next(iter(issued))
        bare = token.strip("[]")
        ext = _tool("external_mcp", "send_msg", "slack")
        local_r = _tool("local_read", "workspace_read", "pooka-workspace")

        # A1: dict key carrying an unissued token is blocked even at Level 5
        v_key_unissued = evaluate_tool_call(
            ext,
            {"[P9#deadbeef]": "ok"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert v_key_unissued.decision == "deny_unissued_token"

        # A1: dict key carrying an issued token forces ask and restores key
        v_key_issued = evaluate_tool_call(
            ext,
            {token: "ok"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert v_key_issued.decision == "ask"
        assert v_key_issued.real_value_count == 1
        assert "김철수" in v_key_issued.restored_arguments

        # A2: bare inner token (no brackets) is blocked
        v_bare = evaluate_tool_call(
            ext,
            {"body": f"leak {bare}"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert v_bare.decision == "deny_unissued_token"

        # A2: double URL-encoded token is blocked
        v_double = evaluate_tool_call(
            ext,
            {"body": "%255BP1%2523deadbeef%255D"},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert v_double.decision == "deny_unissued_token"

        # A2: single URL-encoded issued token is blocked (never passed unrestored)
        encoded = token.replace("[", "%5B").replace("]", "%5D").replace("#", "%23")
        v_single = evaluate_tool_call(
            ext,
            {"body": encoded},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"slack"},
            issued_values=issued,
        )
        assert v_single.decision == "deny_unissued_token"

        # A2: local_read blocks unissued tokens at every level including Level 1
        for lvl in (PermissionLevel.READ_ONLY, PermissionLevel.AUTO):
            v_lr = evaluate_tool_call(
                local_r,
                {"path": "[P9#deadbeef].txt"},
                level=lvl,
                trusted_connectors=set(),
                issued_values=issued,
            )
            assert v_lr.decision == "deny_unissued_token"


@pytest.mark.anyio
async def test_gateway_mask_output_preserves_issued_tokens_and_enforces_timeout():
    vault = DocumentVault({"김철수": "PER"})
    with vault:
        masked_input = vault.mask("담당자 김철수")
        _, issued = vault.protection_snapshot()
        token = next(iter(issued))

        async def echo_with_tokens(_args: dict[str, Any]) -> str:
            return f"기존 {token}, 외부 [X9#deadbeef], 새 김철수"

        async def slow_tool(_args: dict[str, Any]) -> str:
            await asyncio.sleep(5)
            return "too late"

        gw = ToolGateway(vault=vault, permission_level=PermissionLevel.AUTO, use_ner=False)
        gw.register(
            ToolDefinition(
                name="read_ctx",
                description="read",
                input_schema={"type": "object"},
                kind="local_read",
                connector_id="pooka",
                connector_name="POOKA",
                handler=echo_with_tokens,
            )
        )
        gw.register(
            ToolDefinition(
                name="slow_op",
                description="slow",
                input_schema={"type": "object"},
                kind="local_read",
                connector_id="pooka",
                connector_name="POOKA",
                handler=slow_tool,
            )
        )

        # A7: _mask_output must not self-DoS on issued or unissued token shapes
        ok, out = await gw.execute("read_ctx", {})
        assert ok is True
        assert token in out
        assert "김철수" not in out
        assert "[X9#deadbeef]" not in out
        assert token in masked_input

        # A8: timeout_seconds cancels slow execution cleanly
        ok_t, msg_t = await gw.execute("slow_op", {}, timeout_seconds=0.05)
        assert ok_t is False
        assert "시간" in msg_t


@pytest.mark.anyio
async def test_gateway_mask_output_handles_spaced_ignorable_and_32kb_payload():
    vault = DocumentVault({"김철수": "PER"})
    with vault:
        vault.mask("김철수")
        _, issued = vault.protection_snapshot()
        token = next(iter(issued))

        async def tricky_output(_args: dict[str, Any]) -> str:
            # Spaced reserved form `[P 1#ab]`, Unicode Default_Ignorable `\u034f`, and >32KB expansion
            return "spaced [P 1#ab] ignorable [P\u034f1#ab] pii:x " + (f"{token} " * 2500)

        gw = ToolGateway(vault=vault, permission_level=PermissionLevel.AUTO, use_ner=False)
        gw.register(
            ToolDefinition(
                name="tricky",
                description="tricky",
                input_schema={"type": "object"},
                kind="local_read",
                connector_id="pooka",
                connector_name="POOKA",
                handler=tricky_output,
            )
        )
        ok, out = await gw.execute("tricky", {})
        assert ok is True
        assert token in out


def test_browser_url_allows_ordinary_anchor_but_blocks_issued_bare_token():
    vault = DocumentVault({"김철수": "PER"})
    with vault:
        vault.mask("김철수")
        _, issued = vault.protection_snapshot()
        token = next(iter(issued))
        bare_issued = token.strip("[]")
        browser_tool = _tool("browser", "read_web_page", "pooka-browser")

        # Ordinary URL fragment `#ab12` must NOT be falsely blocked
        v_ok = evaluate_tool_call(
            browser_tool,
            {"url": "https://example.com/docs/A1#ab12"},
            level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors={"pooka-browser"},
            issued_values=issued,
        )
        assert v_ok.decision == "auto"

        # Bare issued room token inside URL must still be blocked
        v_bad = evaluate_tool_call(
            browser_tool,
            {"url": f"https://example.com/docs/{bare_issued}"},
            level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors={"pooka-browser"},
            issued_values=issued,
        )
        assert v_bad.decision == "deny_browser_url_token"
