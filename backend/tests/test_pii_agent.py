"""End-to-end: with PII_MODE=rules the cloud model only ever sees tokens.

Uses the real officecli binary (skipped without it): the model writes a token
into a document, the document gets the real value, reading it back reaches the
model masked again, and the streamed reply shows the real value to the user.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from app.agents import assistant as assistant_mod
from app.agents.assistant import Deps, get_agent
from app.core.config import settings
from app.services.agent_session import AgentSession
from app.services.office import get_office_service
from app.services.pii import PiiGuard, PiiVault

pytestmark = pytest.mark.skipif(
    not get_office_service().available, reason="officecli not installed"
)

PHONE, EMAIL = "010-1234-5678", "hong@example.com"
USER = f"제 연락처 {PHONE}, 메일 {EMAIL} 을 보고서에 넣어 주세요."

STEPS: list[tuple[str, dict[str, Any]] | str] = [
    ("office", {"args": ["create", "r.docx", "--locale", "en-US"]}),
    (
        "office",
        {
            "args": [
                "add",
                "r.docx",
                "/body",
                "--type",
                "paragraph",
                "--prop",
                "text=연락처 [PII_PHONE_1] / [PII_EMAIL_1]",
            ]
        },
    ),
    ("office", {"args": ["view", "r.docx", "text"]}),
    "보고서에 [PII_PHONE_1] 와 [PII_EMAIL_1] 을 넣었습니다.",
]


class _Socket:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.events.append(data)


@pytest.fixture(autouse=True)
def _rules_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PII_MODE", "rules")
    monkeypatch.setattr(
        assistant_mod,
        "_build_model",
        lambda name: FunctionModel(lambda m, i: ModelResponse(parts=[])),
    )


@pytest.mark.anyio
async def test_cloud_model_sees_only_tokens_while_documents_and_user_get_real_values(
    tmp_path: Path,
) -> None:
    seen: list[str] = []

    async def stream(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        for message in messages:
            for part in getattr(message, "parts", []):
                content = getattr(part, "content", "")
                seen.append(
                    content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
                )
        seen.append(info.instructions or "")
        step = STEPS[
            min(
                sum(
                    isinstance(p, ToolReturnPart) for m in messages for p in getattr(m, "parts", [])
                ),
                3,
            )
        ]
        if isinstance(step, str):
            # Stream in small pieces so tokens are split across chunks.
            for i in range(0, len(step), 4):
                yield step[i : i + 4]
            return
        name, args = step
        yield {
            0: DeltaToolCall(name=name, json_args=json.dumps(args), tool_call_id=f"c{len(seen)}")
        }

    workspace = tmp_path / "ws"
    workspace.mkdir()
    ws = _Socket()
    session = AgentSession(ws, user=None)  # type: ignore[arg-type]
    session.deps = Deps(workspace=workspace, pii=PiiGuard(PiiVault(workspace / ".pii-vault", "k")))
    assert await session._protect_input(USER)
    assert ws.events[-1]["type"] == "pii_masked" and ws.events[-1]["data"]["count"] == 2

    assistant = get_agent(model_name="openai/unused")
    async with assistant.agent.iter(
        USER, deps=session.deps, model=FunctionModel(stream_function=stream)
    ) as run:
        await session._stream_agent_run(run, USER, [], [])

    model_view = "\n".join(seen)
    assert PHONE not in model_view and EMAIL not in model_view
    assert "[PII_PHONE_1]" in model_view
    assert "Protected personal data" in model_view

    document = await get_office_service().run(workspace, ["view", "r.docx", "text"])
    assert PHONE in document.output and EMAIL in document.output

    streamed = "".join(e["data"]["content"] for e in ws.events if e["type"] == "text_delta")
    assert streamed == f"보고서에 {PHONE} 와 {EMAIL} 을 넣었습니다."
    final = next(e for e in ws.events if e["type"] == "final_result")["data"]["output"]
    assert PHONE in final and "[PII_" not in final
    assert PHONE not in (workspace / ".pii-vault").read_text()
