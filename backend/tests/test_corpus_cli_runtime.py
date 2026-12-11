"""Conformance of the subscription CLI stream and persistence against raw transcripts."""

import asyncio
import json
import tempfile
from collections import Counter
from contextlib import aclosing, asynccontextmanager
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.exceptions import ExternalServiceError
from app.db.base import Base
from app.db.models import Conversation
from app.db.session import create_sqlite_engine
from app.services.protected_runtime import cli, privacy
from app.services.protected_runtime.models import CliTurn
from evals.corpus_io import asset_path, difference, load_cases
from evals.stages import fixture_scope
from pipeline.runtime import cli as local_runtime

# `/cli/prepare` records in the same suite are compared by the evaluation stage runner.
CASES = {key: row for key, row in load_cases("cli").items() if row["stage"] == "cli"}


@pytest.fixture(autouse=True)
def _isolated_cli_workdirs(monkeypatch, tmp_path):
    """CLI turns create a per-room working directory under the temporary directory."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


class ReplayPipes:
    """Read a real request from the adapter, then release raw bytes on its stdout pipe."""

    def __init__(self, source):
        self.engine = source["request"]["engine"]
        self.stdout = asyncio.StreamReader(limit=local_runtime.MAX_OUTPUT)
        self.stdin = self
        self.writes = []
        self.late = b""
        self.control = source["control"]
        files = [asset_path(item["$file"]).read_bytes() for item in source["stdout_files"]]
        self.handshake = {}
        if self.engine == "codex":
            self.handshake = {json.loads(line)["id"]: line for line in files[0].splitlines(True)}
            files = files[1:]
        self.frames = b"".join(files)

    def send_turn_frames(self):
        if self.control["event"] == "client_disconnect":
            # Both disconnect fixtures stop at the sole first visible delta.
            lines = self.frames.splitlines(keepends=True)
            for index, line in enumerate(lines):
                frame = json.loads(line)
                delta = frame.get("params", {}).get("delta")
                claude_text = frame.get("event", {}).get("delta", {}).get("text")
                if self.control["after_client_text"] in (delta, claude_text):
                    self.stdout.feed_data(b"".join(lines[: index + 1]))
                    self.late = b"".join(lines[index + 1 :])
                    assert self.late
                    return
            pytest.fail("Disconnect barrier is missing from the transcript")
        self.stdout.feed_data(self.frames)
        self.stdout.feed_eof()

    def write(self, data):
        self.writes.append(data)
        if self.engine == "codex":
            request = json.loads(data)
            if request["method"] == "turn/start":
                self.send_turn_frames()
            elif request["method"] != "initialized":
                self.stdout.feed_data(self.handshake[request["id"]])

    def close(self):
        if self.engine == "claude":
            self.send_turn_frames()

    async def drain(self):
        pass


@pytest.mark.anyio
@pytest.mark.parametrize(
    "boundary", ["frame-count", "exact-bytes", "extra-byte", "model-reroute", "malformed-params"]
)
async def test_codex_early_notification_limits_and_validation(boundary, monkeypatch, tmp_path):
    rerouted = boundary == "model-reroute"
    case = "cli.codex_model_changed" if rerouted else "cli.codex_normal"
    pipes = ReplayPipes(CASES[case]["input"])
    ack, first, *tail = pipes.frames.splitlines(keepends=True)
    if rerouted:
        pipes.frames = first + ack + b"".join(tail)
        message = "다른 모델"
    elif boundary == "malformed-params":
        pipes.frames = b'{"method":"item/agentMessage/delta","params":[]}\n' + pipes.frames
        message = "형식"
    elif boundary == "frame-count":
        pipes.frames = first * 2 + pipes.frames
        monkeypatch.setattr(local_runtime, "_TURN_ACK_BUFFER_COUNT", 1)
        message = "알림"
    else:
        padded = first.rstrip(b"\n") + b"   \n"
        bound = len(padded) - int(boundary == "extra-byte")
        monkeypatch.setattr(local_runtime, "_TURN_ACK_BUFFER_BYTES", bound)
        pipes.frames = padded + ack + b"".join(tail)
        message = "알림"

    @asynccontextmanager
    async def child(binary, options, cwd, **_launch):
        yield pipes

    monkeypatch.setattr(local_runtime, "open_cli_process", child)
    async with aclosing(cli._codex("fixture", str(tmp_path), "합성", "medium")) as output:
        if boundary == "exact-bytes":
            answer = "".join([part async for part in output])
            assert answer == CASES[case]["expected"]["client_text_joined"]
            return
        with pytest.raises(ExternalServiceError, match=message):
            async for _ in output:
                pytest.fail("Invalid early notifications should prevent streaming")


@pytest.mark.anyio
async def test_standalone_codex_bounds_cumulative_output(monkeypatch, tmp_path):
    pipes = ReplayPipes(CASES["cli.codex_normal"]["input"])
    ack, first, *_ = pipes.frames.splitlines(keepends=True)
    frame = json.loads(first)
    frame["params"]["delta"] = "a" * (local_runtime.MAX_OUTPUT // 2 + 1)
    delta = json.dumps(frame).encode() + b"\n"
    pipes.frames = ack + delta * 2

    @asynccontextmanager
    async def child(binary, options, cwd, **_launch):
        yield pipes

    monkeypatch.setattr(local_runtime, "open_cli_process", child)
    async with aclosing(
        local_runtime.stream_local_cli(
            "codex",
            "fixture",
            str(tmp_path),
            approved_text="test",
            model=cli.CLI_MODELS["codex"],
            effort="medium",
        )
    ) as output:
        assert len(await anext(output)) == local_runtime.MAX_OUTPUT // 2 + 1
        with pytest.raises(local_runtime.LocalCliError):
            await anext(output)


@pytest.mark.anyio
async def test_standalone_codex_rejects_completion_without_turn_id(monkeypatch, tmp_path):
    pipes = ReplayPipes(CASES["cli.codex_normal"]["input"])
    *prefix, terminal = pipes.frames.splitlines(keepends=True)
    frame = json.loads(terminal)
    assert frame["method"] == "turn/completed"
    frame["params"]["turn"] = {}
    pipes.frames = b"".join(prefix) + json.dumps(frame).encode() + b"\n" + terminal

    @asynccontextmanager
    async def child(binary, options, cwd, **_launch):
        yield pipes

    monkeypatch.setattr(local_runtime, "open_cli_process", child)
    async with aclosing(cli._codex("fixture", str(tmp_path), "test", "medium")) as output:
        with pytest.raises(ExternalServiceError):
            _ = [part async for part in output]


@pytest.mark.anyio
async def test_standalone_claude_rejects_non_object_event(monkeypatch, tmp_path):
    pipes = ReplayPipes(CASES["cli.claude_normal"]["input"])
    pipes.frames = b'{"type":"stream_event","event":null}\n'

    @asynccontextmanager
    async def child(binary, options, cwd, **_launch):
        yield pipes

    monkeypatch.setattr(local_runtime, "open_cli_process", child)
    async with aclosing(cli._claude("fixture", str(tmp_path), "test", "medium")) as output:
        with pytest.raises(ExternalServiceError):
            await anext(output)


@pytest.fixture
async def sessions(tmp_path):
    database = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "corpus.sqlite3"))
    )
    try:
        async with database.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.exec_driver_sql("CREATE TABLE recency_writes (room TEXT NOT NULL)")
            await conn.exec_driver_sql(
                "CREATE TRIGGER count_recency AFTER UPDATE OF updated_at ON conversations "
                "BEGIN INSERT INTO recency_writes VALUES (NEW.id); END"
            )
        yield async_sessionmaker(database, expire_on_commit=False)
    finally:
        await database.dispose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case",
    [pytest.param(row, id=key) for key, row in CASES.items()],
)
async def test_subscription_cli(case, sessions, monkeypatch, tmp_path):
    source, fixture = case["input"], case["upstream_fixture"]
    request = cli.CliRequest.model_validate(source["request"])
    control = source["control"]["event"]
    assert control in {"stdout_eof", "client_disconnect", "fail_sqlite_commit"}
    pipes = ReplayPipes(source)
    room = UUID(fixture["room_id"])
    async with sessions.begin() as db:
        db.add(Conversation(id=room, title="Synthetic CLI fixture"))
        await db.flush()
        for prompt, answer in fixture["prior_completed_turns"]:
            db.add(
                CliTurn(conversation_id=room, engine=request.engine, prompt=prompt, answer=answer)
            )

    starts = []
    closed_streams = []
    runtime = []
    disconnected = False

    @asynccontextmanager
    async def child(binary, options, cwd, **_launch):
        starts.append(options)
        try:
            yield pipes
        finally:
            if disconnected:
                pipes.stdout.feed_data(pipes.late)
                pipes.stdout.feed_eof()
                closed_streams.append(True)

    def commit_error(session):
        session.flush()
        raise SQLAlchemyError("Synthetic commit failure")

    @asynccontextmanager
    async def db_context():
        async with sessions.begin() as db:
            if control == "fail_sqlite_commit":
                event.listen(db.sync_session, "before_commit", commit_error, once=True)
            yield db

    runner_name = "_" + request.engine
    runner = getattr(cli, runner_name)

    async def observe_runner(*args, **kwargs):
        try:
            async with aclosing(runner(*args, **kwargs)) as stream:
                async for chunk in stream:
                    yield chunk
        except GeneratorExit:
            runtime.append("cancelled")
            raise
        except Exception:
            runtime.append("failed")
            raise
        else:
            runtime.append("completed")

    monkeypatch.setattr(local_runtime, "open_cli_process", child)
    monkeypatch.setattr(cli, runner_name, observe_runner)
    monkeypatch.setattr(cli, "get_db_context", db_context)
    monkeypatch.setattr(cli, "ner_spans", lambda _: ())
    bindings = fixture.get("synthetic_vault", [])
    if bindings:
        scope = fixture_scope(item["token"] for item in bindings)
        monkeypatch.setattr(privacy, "secrets", SimpleNamespace(token_hex=lambda size: scope))
    terms = {item["local_value"]: item["kind"] for item in bindings}

    events = []
    end = "clean_eof"
    async with (
        asyncio.timeout(3),
        aclosing(
            cli.stream_cli(room, request, "fixture", terms, {}, fixture["prior_completed_turns"])
        ) as stream,
    ):
        async for line in stream:
            message = json.loads(line)
            events.append(message)
            if message["type"] == "done":
                async with sessions() as db:
                    committed = await cli.recent_cli_turns(db, room)
                assert committed and committed[-1][0] == request.text, "done preceded persistence"
            if control == "fail_sqlite_commit" and message["type"] == "error":
                assert (
                    "저장" in message["text"] and "Synthetic commit failure" not in message["text"]
                )
            if control == "client_disconnect" and message["type"] == "text":
                assert message["text"] == source["control"]["after_client_text"]
                disconnected = True
                end = "client_disconnected"
                break

    if request.engine == "codex":
        requests = [json.loads(data) for data in pipes.writes]
        turn = requests[-1]
        assert turn["method"] == "turn/start"
        assert turn["params"]["model"] == fixture["release_model"]
        assert turn["params"]["effort"] == request.effort
        child_text = turn["params"]["input"][0]["text"]
    else:
        options = starts[0]
        assert options[options.index("--model") + 1] == fixture["release_model"]
        assert options[options.index("--effort") + 1] == request.effort
        child_text = b"".join(pipes.writes).decode("utf-8")

    async with sessions.begin() as db:
        turns = list(
            await db.scalars(
                select(CliTurn).where(CliTurn.conversation_id == room).order_by(CliTurn.id)
            )
        )
        recency_writes = await db.scalar(text("SELECT COUNT(*) FROM recency_writes"))
    new_turns = turns[len(fixture["prior_completed_turns"]) :]
    assert all(turn.prompt == request.text and turn.engine == request.engine for turn in new_turns)
    types = [item["type"] for item in events]
    counts = Counter(types)
    assert types[0] == "start"
    assert all(kind in {"start", "text", "saving", "done", "error"} for kind in types)
    assert all(kind not in {"done", "error"} for kind in types[:-1])
    assert len(runtime) == 1
    observed = {
        "expected": {
            "child_input_text": child_text,
            "runtime_outcome": runtime[0],
            "client_text_joined": "".join(
                item["text"] for item in events if item["type"] == "text"
            ),
            "client_terminal": types[-1] if types[-1] in {"done", "error"} else None,
            "stored_answer": new_turns[-1].answer if new_turns else None,
            "stream_end": end,
        },
        "effects": {
            "child_starts": len(starts),
            "client_start_events": counts["start"],
            "client_done_events": counts["done"],
            "client_error_events": counts["error"],
            "committed_turns": len(new_turns),
            "room_recency_updates": recency_writes,
            "cancelled_streams_closed": len(closed_streams),
        },
    }
    golden = {"expected": case["expected"], "effects": case["effects"]}
    mismatch = difference(golden, observed, tmp_path)
    assert mismatch is None, mismatch
