"""Antigravity CLI (`agy`) runs as a text-only chat runner with every tool refused."""

import json
import stat
import sys
from contextlib import aclosing
from pathlib import Path
from textwrap import dedent

import pytest

from app.core.exceptions import ExternalServiceError, ValidationError
from app.services.protected_runtime import doctor
from app.services.protected_runtime.cli import CliRequest
from app.services.protected_runtime.cli_account import CliAccountService
from pipeline.runtime import LocalCliError
from pipeline.runtime.cli import (
    MASKED_VALUE_NOTICE,
    agy_catalog,
    discover_cli_models,
    stream_local_cli,
)

LISTING = """Fetching available models...
gemini-4-neon-high\tGemini 4 Neon (High)
gemini-4-neon-low\tGemini 4 Neon (Low)
gemini-4-neon-medium\tGemini 4 Neon (Medium)
gemini-pro-orchestrator\tOrchestrator (Carbon)
claude-opus-5-5-low\tClaude Opus 5.5 (Low)
"""


def test_models_are_grouped_with_their_effort_levels() -> None:
    assert agy_catalog(LISTING) == [
        {
            "model": "gemini-4-neon",
            "displayName": "Gemini 4 Neon",
            "efforts": ["low", "medium", "high"],
        },
        {"model": "claude-opus-5-5", "displayName": "Claude Opus 5.5", "efforts": ["low"]},
    ]


def fake_agy(tmp_path: Path, frames: list[dict]) -> tuple[Path, Path]:
    binary, record = tmp_path / "agy", tmp_path / "args.json"
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, sys
            json.dump(sys.argv[1:], open({str(record)!r}, "w"))
            for frame in {frames!r}:
                print(json.dumps(frame), flush=True)
            """
        )
    )
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    return binary, record


def turn(model: str, *steps: dict, status: str = "SUCCESS", response: str = "") -> list[dict]:
    return [
        {"event": "init", "init": {"model": model}},
        *({"event": "step_update", "step_update": step} for step in steps),
        {"event": "result", "result": {"status": status, "response": response}},
    ]


async def run(binary: Path, tmp_path: Path, model: str = "gemini-4-neon") -> str:
    output = stream_local_cli(
        "agy", str(binary), str(tmp_path), approved_text="--질문 [P1#ab]", model=model, effort="low"
    )
    async with aclosing(output) as chunks:
        return "".join([chunk async for chunk in chunks])


@pytest.mark.anyio
async def test_print_mode_puts_instructions_after_the_notice_and_before_the_turn(
    tmp_path: Path,
) -> None:
    frames = turn(
        "gemini-4-neon", {"step_type": "agent_response", "text_delta": "네"}, response="네"
    )
    binary, record = fake_agy(tmp_path, frames)
    output = stream_local_cli(
        "agy",
        str(binary),
        str(tmp_path),
        approved_text="--질문 [P1#ab]",
        model="gemini-4-neon",
        effort="low",
        extra_instructions="답변 끝에 <pooka-meta> 블록을 붙이세요.",
    )
    async with aclosing(output) as chunks:
        assert "".join([chunk async for chunk in chunks]) == "네"

    args = json.loads(record.read_text())
    assert args[0] == (
        f"--print={MASKED_VALUE_NOTICE}\n\n답변 끝에 <pooka-meta> 블록을 붙이세요.\n\n--질문 [P1#ab]"
    )


@pytest.mark.anyio
async def test_a_turn_streams_text_and_refuses_every_tool(tmp_path: Path) -> None:
    frames = turn(
        "gemini-4-neon",
        {"step_type": "agent_response", "text_delta": "안녕 "},
        {"step_type": "agent_response", "text_delta": "[P1#ab]"},
        response="안녕 [P1#ab]님",
    )
    binary, record = fake_agy(tmp_path, frames)

    assert await run(binary, tmp_path) == "안녕 [P1#ab]님"

    args = json.loads(record.read_text())
    assert args[0] == f"--print={MASKED_VALUE_NOTICE}\n\n--질문 [P1#ab]"
    settings = json.loads(args[args.index("--settings") + 1])
    assert set(settings["permissions"]["deny"]) >= {
        "read_file(*)",
        "command(*)",
        "mcp(*)",
        "read_url(*)",
    }
    assert args[args.index("--model") + 1 : args.index("--model") + 4] == [
        "gemini-4-neon",
        "--effort",
        "low",
    ]
    assert "--disable-slash-commands" in args


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("frames", "message"),
    [
        (turn("gemini-4-neon", {"step_type": "tool", "tool_name": "read_file"}), "도구"),
        (turn("gemini-4-carbon", response="x"), "모델"),
        (turn("gemini-4-neon", status="ERROR"), "완료하지"),
        (
            turn(
                "gemini-4-neon",
                {"step_type": "agent_response", "text_delta": "abc"},
                response="xyz",
            ),
            "일치",
        ),
        (turn("gemini-4-neon", {"step_type": "browser_action"}), "알 수 없는 단계"),
        (
            [{"event": "init", "init": {"model": "gemini-4-neon"}}, {"event": "tool_call"}],
            "알 수 없는 응답",
        ),
        (
            [
                {
                    "event": "step_update",
                    "step_update": {"step_type": "agent_response", "text_delta": "x"},
                },
                *turn("gemini-4-neon"),
            ],
            "모델",
        ),
    ],
)
async def test_a_tool_step_another_model_or_a_failed_turn_ends_the_run(
    tmp_path: Path, frames: list[dict], message: str
) -> None:
    binary, _ = fake_agy(tmp_path, frames)
    with pytest.raises(LocalCliError, match=message):
        await run(binary, tmp_path)


@pytest.mark.anyio
async def test_antigravity_sign_out_stays_in_the_cli() -> None:
    with pytest.raises(ValidationError):
        await CliAccountService().logout("agy")


@pytest.mark.anyio
async def test_a_model_list_longer_than_one_read_is_read_to_the_end(tmp_path: Path) -> None:
    binary = tmp_path / "agy"
    rows = "".join(f"model-{i:05d}-low\tModel {i} (Low)\n" for i in range(4000))
    listing = tmp_path / "listing.txt"
    listing.write_text(rows)
    binary.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdout.write(open({str(listing)!r}).read())\n"
    )
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)

    models = await discover_cli_models("agy", str(binary))

    assert len(models) == 4000
    assert models[-1]["model"] == "model-03999"


@pytest.mark.anyio
async def test_the_default_antigravity_model_is_checked_against_the_chosen_effort(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = doctor.RuntimeInfo(
        id="agy",
        label="Antigravity CLI",
        installed=True,
        auth="configured",
        protocol="ready",
        available=True,
        location="external",
        detail="",
        models=[
            doctor.RuntimeModel(id="gemini-4-neon", label="Gemini 4 Neon", efforts=["low", "high"])
        ],
    )
    monkeypatch.setattr(doctor, "resolve_cli", lambda engine: "/usr/bin/true")

    async def checked(*args: object, **kwargs: object) -> doctor.RuntimeInfo:
        return state

    monkeypatch.setattr(doctor, "_cli", checked)

    def request(effort: str) -> CliRequest:
        return CliRequest.model_validate(
            {
                "engine": "agy",
                "effort": effort,
                "text": "q",
                "allow_external": True,
                "protected": False,
            }
        )

    assert await doctor.check_cli(request("low"))
    with pytest.raises(ExternalServiceError):
        await doctor.check_cli(request("medium"))
