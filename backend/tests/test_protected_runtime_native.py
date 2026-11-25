"""Opt-in native boundary regression. All text, auth and network peers are fixtures."""

import asyncio
import json
import os
from pathlib import Path

import pytest

from app.core.config import settings
from app.core.exceptions import ExternalServiceError
from app.services.protected_runtime import run_protected_document
from app.services.protected_runtime.isolated_claude import (
    run_isolated,
    sandbox_argv,
    supported_binary,
)

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.getenv("POOKA_NATIVE_PRIVACY_TEST", os.getenv("AGENT_KIT_NATIVE_PRIVACY_TEST")) != "1",
        reason="requires macOS seatbelt and local listening sockets",
    ),
]


async def test_installed_claude_calls_loopback_and_restores_only_after_actual_inference(
    monkeypatch,
):
    if not supported_binary():
        pytest.skip("native Claude binary outside tested profile")
    observed = []

    async def endpoint(reader, writer):
        headers = await reader.readuntil(b"\r\n\r\n")
        length = next(
            int(line.split(b":")[1])
            for line in headers.lower().splitlines()
            if line.startswith(b"content-length:")
        )
        body = json.loads(await reader.readexactly(length))
        observed.append(body)
        projection = json.loads(body["messages"][1]["content"])
        proposed = {
            "schema_version": 1,
            "changes": [
                {
                    "target_ref": "t1",
                    "evidence_refs": ["e1"],
                    "value": projection["evidence"][0]["text"],
                }
            ],
        }
        data = json.dumps(
            {"choices": [{"message": {"content": json.dumps(proposed, ensure_ascii=False)}}]}
        ).encode()
        writer.write(
            f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode()
            + data
        )
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(endpoint, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setattr(settings, "DOCUMENT_LOCAL_BASE_URL", f"http://127.0.0.1:{port}/v1")
        monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
        output = await run_protected_document(
            engine="claude-local",
            instruction="검토",
            evidence={"e1": "합성 담당자 홍길동 · 010-2345-6789"},
            targets={"t1": "선택한 셀"},
            terms={"홍길동": "PER"},
            proposal_schema={"type": "object"},
        )
    assert (
        len(observed) == 1
        and "홍길동" not in str(observed)
        and "010-2345-6789" not in str(observed)
    )
    assert "[PII:PER_" in str(observed) and "[PII:TEL_" in str(observed)
    assert "system-reminder" not in str(observed) and "cwd" not in str(observed)
    assert output["changes"][0]["value"] == "합성 담당자 홍길동 · 010-2345-6789"


async def test_native_profile_allows_private_workspace_and_only_selected_loopback_peer(tmp_path):
    work = tmp_path / "run"
    work.mkdir()
    inside = work / "permitted.txt"
    outside = tmp_path / "original.txt"
    inside.write_text("selected")
    outside.write_text("synthetic original")
    seen = []

    async def accept(reader, writer):
        seen.append(True)
        writer.close()

    async with (
        await asyncio.start_server(accept, "127.0.0.1", 0) as yes,
        await asyncio.start_server(accept, "127.0.0.1", 0) as no,
    ):
        port = yes.sockets[0].getsockname()[1]
        other = no.sockets[0].getsockname()[1]

        async def probe(binary, args):
            proc = await asyncio.create_subprocess_exec(
                *sandbox_argv(Path(binary), work.resolve(), port),
                *args,
                cwd=work,
                env={"HOME": str(work), "PATH": "/usr/bin:/bin"},
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await proc.communicate()
            return proc.returncode, out, err

        assert await probe("/bin/cat", [str(inside)]) == (0, b"selected", b"")
        assert (await probe("/bin/cat", [str(outside)]))[0] != 0
        opts = ["-4", "-z", "-w", "2", "127.0.0.1"]
        assert (await probe("/usr/bin/nc", [*opts, str(other)]))[0] != 0
        allowed = await probe("/usr/bin/nc", [*opts, str(port)])
        assert allowed[0] == 0, allowed
    assert len(seen) == 1


async def test_cancelling_native_run_terminates_pending_model_request():
    if not supported_binary():
        pytest.skip("native Claude binary outside tested profile")
    entered = asyncio.Event()
    stopped = asyncio.Event()

    async def infer() -> str:
        entered.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    run = asyncio.create_task(run_isolated(prompt="synthetic cancellation", infer=infer))
    try:
        await asyncio.wait_for(entered.wait(), timeout=15)
    finally:
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(run, timeout=5)
    assert stopped.is_set()


async def test_failed_upstream_releases_cli_without_waiting_for_provider_retries():
    if not supported_binary():
        pytest.skip("native Claude binary outside tested profile")
    calls = 0

    async def fail() -> str:
        nonlocal calls
        calls += 1
        raise OSError("synthetic model offline")

    with pytest.raises(ExternalServiceError, match="모델이 추론에 실패"):
        await asyncio.wait_for(run_isolated(prompt="synthetic server failure", infer=fail), 15)
    assert calls == 1


@pytest.mark.skipif(
    os.getenv("POOKA_LIVE_LOCAL_MODEL", os.getenv("AGENT_KIT_LIVE_LOCAL_MODEL")) != "1",
    reason="requires a user-selected loopback model",
)
async def test_real_local_model_selected_cell_and_web_summary():
    from app.schemas.documents import ModelProposal, Proposal
    from app.services.monitoring.summary import SummaryRequest, summarize
    from app.services.protected_runtime import preview_protected_document

    if not supported_binary():
        pytest.skip("native Claude binary outside tested profile")
    context = {
        "scope": "synthetic-local-smoke",
        "engine": "claude-local",
        "targets": {"t1": "contact phone"},
        "evidence": {"e1": "010-2345-6789"},
        "instruction": (
            "Set the contact cell to the phone number in the evidence. Copy the protected token "
            "exactly. Return schema_version 1 and one changes entry with op set_cell_value, "
            'target_ref t1, evidence_refs ["e1"] and value equal to that token.'
        ),
        "proposal_schema": ModelProposal.model_json_schema(),
    }
    selected = await preview_protected_document(**context)
    assert "010-2345-6789" not in str(selected["payload"])
    raw = await run_protected_document(**context, preview_id=selected["preview_id"])
    proposal = Proposal.model_validate(raw)
    assert [(c.target_ref, c.evidence_refs, c.value) for c in proposal.changes] == [
        ("t1", ["e1"], "010-2345-6789")
    ]
    changed = await summarize(
        SummaryRequest(
            "local", False, "교육 일정은 3월 2일입니다.", "교육 일정은 3월 9일입니다.", {}, {}, None
        )
    )
    assert "9" in changed
