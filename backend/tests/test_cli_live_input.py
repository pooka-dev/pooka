"""Validate run-scoped Claude follow-up and question answers through a real child process."""

import asyncio
import json
import sys
import tempfile
from contextlib import aclosing
from textwrap import dedent
from uuid import UUID, uuid4

import pytest
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.exceptions import BadRequestError, NotFoundError
from app.db.base import Base
from app.db.models import Conversation
from app.db.session import create_sqlite_engine
from app.services.protected_runtime import cli, live_input
from app.services.protected_runtime.live_input import (
    AnswerInput,
    FollowupInput,
    FollowupPlanRequest,
    find_input,
)


@pytest.mark.anyio
@pytest.mark.parametrize("ignored", ["", "\u034f"], ids=["plain", "combining-grapheme-joiner"])
async def test_live_text_and_question_use_one_run_and_vault(tmp_path, monkeypatch, ignored: str):
    binary = tmp_path / "synthetic-claude"
    wire = tmp_path / "inputs"
    model = cli.CLI_MODELS["claude"]
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json
            import re
            import sys
            from pathlib import Path

            def emit(kind, **data):
                print(json.dumps({{"type": kind, "session_id": "fixture-run", **data}}), flush=True)

            def take():
                data = json.loads(sys.stdin.readline())
                with Path({str(wire)!r}).open("a") as output:
                    output.write(json.dumps(data) + "\\n")
                return data

            def result(text):
                emit("assistant", message={{"model": {model!r}}})
                emit("result", subtype="success", result=text)

            init = json.loads(sys.stdin.readline())
            assert init["request"] == {{"subtype": "initialize", "sdkMcpServers": ["pooka"]}}
            print(json.dumps({{"type": "control_response", "response": {{
                "subtype": "success", "request_id": init["request_id"], "response": {{}}}}}}), flush=True)
            start = take()["message"]["content"][0]["text"]
            name = re.search(r"\u005c\u005bP1#[0-9a-f]+\u005c\u005d", start).group()
            token = re.search(r"\u005c\u005bT1#[0-9a-f]+\u005c\u005d", start).group()
            emit("system", subtype="init", model={model!r}, tools=["AskUserQuestion", "mcp__pooka__read_web_page"])
            take()
            question_data = {{
                "subtype": "can_use_tool", "tool_name": "AskUserQuestion",
                "requires_user_interaction": True, "input": {{
                    "questions": [{{"question": "연락처 " + token + "을 사용할까요?",
                                   "options": [{{"label": name}}, {{"label": "아니오"}}]}},
                                  {{"question": "추가 내용?",
                                   "options": [{{"label": "없음"}}]}}],
                }},
            }}
            emit("control_request", request_id="cancel-this", request=question_data)
            emit("control_cancel_request", request_id="cancel-this")
            emit("control_request", request_id="fixture-question", request=question_data)
            emit("control_cancel_request", request_id="unrelated-question")
            response = take()
            assert response["response"]["request_id"] == "fixture-question"
            result("선택을 확인했습니다.")
            result("추가 입력 " + token + "을 확인했습니다.")
            """
        )
    )
    binary.chmod(0o700)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    db = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(tmp_path / "db")))
    sessions = async_sessionmaker(db, expire_on_commit=False)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    name = "김해온"
    followup_name = name[0] + ignored + name[1:]
    monkeypatch.setattr(cli, "ner_spans", lambda text: [(0, len(name), "PER")])
    monkeypatch.setattr(live_input, "ner_spans", lambda text: [])
    owner, room = uuid4(), uuid4()
    try:
        async with db.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as session:
            session.add(Conversation(id=room, title="합성 방"))
        request = cli.CliRequest(
            engine="claude",
            text=f"{name} 연락처 010-0000-1234",
            live_input=True,
            allow_external=True,
            protected=False,
        )
        async with aclosing(
            cli.stream_cli(room, request, str(binary), {}, {}, [], owner=owner)
        ) as events:
            start = json.loads(await anext(events))
            run = UUID(start["run"])
            assert start["followup"] == "queued"
            live = find_input(owner, room, run)
            with pytest.raises(NotFoundError):
                find_input(uuid4(), room, run)
            await_question = asyncio.create_task(anext(events))
            async with asyncio.timeout(5):
                while not live.channel.available:
                    await asyncio.sleep(0.01)
                source = (
                    "보내지 않을 자료 "
                    + "x" * 11_980
                    + "\n"
                    + followup_name
                    + " 010-0000-1234 다음으로 010-0000-4321 확인"
                )
                plan = await live.plan(FollowupPlanRequest(text=source))
                fragment = plan.fragments[-1]
                extra = FollowupInput(
                    attempt=uuid4(),
                    text=source[fragment.start : fragment.end],
                    selection={"id": plan.id, "fragment": len(plan.fragments) - 1},
                )
                first = await live.append(extra)
                assert first.preview == fragment.preview
                assert first.available is True
                assert await live.append(extra) == first
                earlier = json.loads(await await_question)
                cancelled = json.loads(await anext(events))
                assert earlier["type"] == "question"
                assert cancelled["type"] == "question_cancelled"
                assert cancelled["id"] == earlier["question"]["id"]
                event = json.loads(await anext(events))
            assert event["type"] == "question"
            assert event["question"]["id"] != "fixture-question"
            assert "010-0000-1234" in event["question"]["items"][0]["prompt"]
            assert event["question"]["items"][0]["choices"][0] == name
            with pytest.raises(BadRequestError) as pending_question:
                await live.append(FollowupInput(attempt=uuid4(), text="질문 답변 전에 온 입력"))
            assert pending_question.value.code == "CLI_FOLLOWUP_NOT_ACCEPTED"
            assert pending_question.value.details == {"available": True}
            answer = AnswerInput(
                question=event["question"]["id"],
                answers=[
                    {"choice": 0},
                    {"text": f"{followup_name} 010-0000-1234 또는 010-0000-9876"},
                ],
            )
            with pytest.raises(BadRequestError):
                await live.answer(answer.model_copy(update={"question": cancelled["id"]}))
            receipt = await live.answer(answer)
            assert "010-0000-" not in receipt.preview
            assert "available" not in receipt.model_dump()
            with pytest.raises(BadRequestError):
                await live.answer(answer)
            remaining = [json.loads(line) async for line in events]
            assert remaining[-1]["type"] == "done"
            assert "010-0000-1234" in "".join(item["text"] for item in remaining)
            with pytest.raises(NotFoundError):
                find_input(owner, room, run)
        process_inputs = [json.loads(line) for line in wire.read_text().splitlines()]
        assert len(process_inputs) == 3
        encoded = json.dumps(process_inputs, ensure_ascii=False)
        assert "010-0000-" not in encoded
        assert name not in encoded and followup_name not in encoded
        assert "보내지 않을 자료" not in encoded
        assert encoded.count("[P1#") >= 5
        assert encoded.count("[T1#") == 5  # start, follow-up, question text/key and reply
        async with sessions() as session:
            turns = await cli.recent_cli_turns(session, room)
            assert "010-0000-4321" in turns[0][0]
            assert "010-0000-9876" in turns[0][0]
    finally:
        await db.dispose()
