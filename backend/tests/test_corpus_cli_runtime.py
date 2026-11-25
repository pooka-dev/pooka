"""Conformance of the subscription CLI stream and persistence against raw transcripts."""

import asyncio
import json
from collections import Counter
from contextlib import aclosing, asynccontextmanager
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.base import Base
from app.db.models import Conversation
from app.db.session import create_sqlite_engine
from app.services.protected_runtime import cli, privacy
from app.services.protected_runtime.models import CliTurn
from evals.corpus_io import asset_path, difference, load_cases
from tests.corpus_regressions import ObservedRegression, known_failure

CASES = load_cases("cli")
PREFIX = "표 2행의 금액은 "
SUFFIX = "15000원입니다."
MISSED_PREFIX = {"client_text_joined": SUFFIX, "stored_answer": SUFFIX}
# Only these exact differences from the oracle are known failures. A new extra turn,
# a foreign chunk, or a different terminal event must still fail CI.
KNOWN_RESULTS = {
    "cli.codex_early_delta": (
        "Codex dropped text before turn/start acknowledgement",
        MISSED_PREFIX,
        {},
    ),
    "cli.codex_interleaved": (
        "Codex dropped current-turn text during interleaving",
        MISSED_PREFIX,
        {},
    ),
    "cli.codex_early_completion": (
        "Codex dropped completion before turn/start acknowledgement",
        {
            "runtime_outcome": "failed",
            "client_text_joined": "",
            "client_terminal": "error",
            "stored_answer": None,
        },
        {
            "client_done_events": 0,
            "client_error_events": 1,
            "committed_turns": 0,
            "room_recency_updates": 0,
        },
    ),
    "cli.claude_partial_final": (
        "Claude lost the suffix of the final text",
        {"client_text_joined": PREFIX, "stored_answer": PREFIX},
        {},
    ),
    "cli.claude_conflicting_final": (
        "Claude committed a prefix despite a conflicting final text",
        {"runtime_outcome": "completed", "client_terminal": "done", "stored_answer": PREFIX},
        {
            "client_done_events": 1,
            "client_error_events": 0,
            "committed_turns": 1,
            "room_recency_updates": 1,
        },
    ),
    "cli.claude_commit_failure": (
        "Injected commit failure escaped without an error event",
        {"client_terminal": None, "stream_end": "unhandled_sqlalchemy_error"},
        {"client_error_events": 0},
    ),
}


class ReplayPipes:
    """Read a real request from the adapter, then release raw bytes on its stdout pipe."""

    def __init__(self, source):
        self.engine = source["request"]["engine"]
        self.stdout = asyncio.StreamReader()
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
    [
        pytest.param(
            row, id=key, marks=known_failure(KNOWN_RESULTS[key][0]) if key in KNOWN_RESULTS else ()
        )
        for key, row in CASES.items()
    ],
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
    async def child(binary, options, cwd):
        starts.append(options)
        try:
            yield pipes
        finally:
            if disconnected:
                pipes.stdout.feed_data(pipes.late)
                pipes.stdout.feed_eof()
                closed_streams.append(True)

    injected_error = SQLAlchemyError("Synthetic commit failure")

    def commit_error(_session):
        raise injected_error

    @asynccontextmanager
    async def db_context():
        async with sessions.begin() as db:
            if control == "fail_sqlite_commit":
                event.listen(db.sync_session, "before_commit", commit_error, once=True)
            yield db

    runner_name = "_" + request.engine
    runner = getattr(cli, runner_name)

    async def observe_runner(*args):
        try:
            async with aclosing(runner(*args)) as stream:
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

    monkeypatch.setattr(cli, "_child", child)
    monkeypatch.setattr(cli, runner_name, observe_runner)
    monkeypatch.setattr(cli, "get_db_context", db_context)
    monkeypatch.setattr(cli, "ner_spans", lambda _: ())
    bindings = fixture.get("synthetic_vault", [])
    if bindings:
        scope = bindings[0]["token"].split("_")[-2]
        monkeypatch.setattr(privacy, "secrets", SimpleNamespace(token_hex=lambda size: scope))
    terms = {item["local_value"]: item["kind"] for item in bindings}

    events = []
    end = "clean_eof"
    try:
        async with (
            asyncio.timeout(3),
            aclosing(
                cli.stream_cli(
                    room, request, "fixture", terms, {}, fixture["prior_completed_turns"]
                )
            ) as stream,
        ):
            async for line in stream:
                message = json.loads(line)
                events.append(message)
                if message["type"] == "done":
                    async with sessions() as db:
                        committed = await cli.recent_cli_turns(db, room)
                    assert committed and committed[-1][0] == request.text, (
                        "done preceded persistence"
                    )
                if control == "client_disconnect" and message["type"] == "text":
                    assert message["text"] == source["control"]["after_client_text"]
                    disconnected = True
                    end = "client_disconnected"
                    break
    except SQLAlchemyError as exc:
        if exc is not injected_error:
            raise
        end = "unhandled_sqlalchemy_error"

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
    assert all(kind in {"start", "text", "done", "error"} for kind in types)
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
    if mismatch and case["case_id"] in KNOWN_RESULTS:
        reason, outputs, effects = KNOWN_RESULTS[case["case_id"]]
        known = {"expected": case["expected"] | outputs, "effects": case["effects"] | effects}
        if difference(known, observed, tmp_path) is None:
            raise ObservedRegression(f"{reason}: {mismatch}")
    assert mismatch is None, mismatch
