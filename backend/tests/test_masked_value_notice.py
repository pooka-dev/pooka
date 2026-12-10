"""Every chat runner learns that placeholder tokens are masked values, not things to look up."""

from contextlib import asynccontextmanager

import pytest

from app.services.protected_runtime import api_runners
from pipeline.privacy.document import TOKEN, token_shaped
from pipeline.runtime import cli
from pipeline.runtime.cli import MASKED_VALUE_NOTICE


def test_the_notice_describes_placeholders_without_writing_one() -> None:
    # A quoted example token would fail restoration as one this run never issued.
    assert TOKEN.search(MASKED_VALUE_NOTICE) is None
    assert not token_shaped(MASKED_VALUE_NOTICE)
    for rule in ("not a file name", "never search files", "after #", "tool-call markup"):
        assert rule in MASKED_VALUE_NOTICE


def test_api_runners_send_the_notice_as_instructions() -> None:
    assert MASKED_VALUE_NOTICE in api_runners._INSTRUCTIONS


@pytest.mark.anyio
@pytest.mark.parametrize("live", [False, True])
async def test_claude_gets_the_notice_as_an_appended_system_prompt(monkeypatch, live) -> None:
    sent: list[str] = []

    def capture(binary, opts, cwd, **kwargs):
        sent.extend(opts)
        raise cli.LocalCliError("captured")

    monkeypatch.setattr(cli, "open_cli_process", capture)
    continuation = cli.ClaudeContinuation(page_tool=True) if live else None
    stream = (
        cli.stream_claude_live(
            "/tmp/claude",
            "/tmp",
            approved_text="x",
            model="m",
            effort="high",
            continuation=continuation,
        )
        if continuation
        else cli.stream_local_cli(
            "claude", "/tmp/claude", "/tmp", approved_text="x", model="m", effort="high"
        )
    )
    with pytest.raises(cli.LocalCliError):
        async for _ in stream:
            pass
    assert sent[sent.index("--append-system-prompt") + 1] == MASKED_VALUE_NOTICE


@pytest.mark.anyio
@pytest.mark.parametrize("page", [False, True])
async def test_codex_gets_the_notice_in_developer_instructions(monkeypatch, page) -> None:
    started: dict = {}

    @asynccontextmanager
    async def session(*args, **kwargs):
        yield object(), {"high"}

    async def rpc(proc, ident, method, params):
        started.update(params)
        raise cli.LocalCliError("captured")

    monkeypatch.setattr(cli, "codex_session", session)
    monkeypatch.setattr(cli, "_rpc", rpc)
    channel = cli.CodexPageChannel() if page else None
    with pytest.raises(cli.LocalCliError):
        async for _ in cli._codex(
            "/tmp/codex", "/tmp", "x", "high", "gpt", lambda status: None, page=channel
        ):
            pass
    assert started["developerInstructions"].endswith(MASKED_VALUE_NOTICE)
    assert ("dynamicTools" in started) is page


@pytest.mark.anyio
async def test_a_scheduled_agy_prompt_counts_the_notice_against_the_argument_limit() -> None:
    from types import SimpleNamespace

    from app.services.monitoring import prompt_runner

    room = prompt_runner.AGY_MAX_UTF16_UNITS - len(prompt_runner._CLI_PREAMBLE) - 2
    job = SimpleNamespace(engine="agy")
    with pytest.raises(cli.LocalCliError, match="command-line limit"):
        await prompt_runner._execute_cli(job, "/tmp/agy", "a" * room, model="m", effort="high")


@pytest.mark.anyio
async def test_a_scheduled_agy_prompt_that_fits_with_the_notice_still_runs(monkeypatch) -> None:
    from types import SimpleNamespace

    from app.services.monitoring import prompt_runner

    room = (
        prompt_runner.AGY_MAX_UTF16_UNITS
        - len(prompt_runner._CLI_PREAMBLE)
        - len(MASKED_VALUE_NOTICE)
        - 4
    )
    monkeypatch.setattr(
        prompt_runner, "room_workdir", lambda room_id: (_ for _ in ()).throw(RuntimeError("past"))
    )
    job = SimpleNamespace(engine="agy", room_id=None)
    with pytest.raises(RuntimeError, match="past"):
        await prompt_runner._execute_cli(job, "/tmp/agy", "a" * room, model="m", effort="high")
