"""End-to-end: a scripted model drives the real officecli binary and A2UI through AgentSession.

Skipped when officecli is not installed (run `make officecli`).
"""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from app.agents import assistant as assistant_mod
from app.agents.a2ui import BASIC_CATALOG_ID, OFFICE_CATALOG_ID, create_processor
from app.agents.assistant import Deps, get_agent
from app.services.agent_session import AgentSession
from app.services.diagram import get_diagram_service
from app.services.office import get_office_service

pytestmark = pytest.mark.skipif(
    not get_office_service().available, reason="officecli not installed (make officecli)"
)

CAPS = {"1.0": {"supportedCatalogIds": [BASIC_CATALOG_ID, OFFICE_CATALOG_ID]}}

BATCH = json.dumps(
    [
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Q4 Report", "style": "Heading1"},
        },
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Revenue grew 25%."},
        },
    ]
)
UI = """surface("next_steps")
root = Column([Text("What next?"), Button(Text("Make slides"), action=Event("make_slides", {file: "report.docx"}))])"""

SCRIPT: list[ToolCallPart | TextPart] = [
    ToolCallPart("office", {"args": ["create", "report.docx"]}),
    ToolCallPart("office", {"args": ["batch", "report.docx", "--commands", BATCH]}),
    ToolCallPart("office", {"args": ["view", "report.docx", "outline"]}),
    ToolCallPart(
        "office",
        {"args": ["add", "report.docx", "/body", "--type", "picture", "--prop", "src=/etc/hosts"]},
    ),
    ToolCallPart("show_document", {"file": "report.docx", "title": "Q4 Report"}),
    ToolCallPart("show_ui", {"payload": 'surface("bad")\nroot = Column([Chart("x")])'}),
    ToolCallPart("show_ui", {"payload": UI}),
    TextPart("Your report is ready."),
]


@pytest.fixture(autouse=True)
def _no_provider_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Build agents with a placeholder model; each test passes its FunctionModel to run()."""
    monkeypatch.setattr(
        assistant_mod,
        "_build_model",
        lambda name: FunctionModel(lambda m, i: ModelResponse(parts=[])),
    )


class FakeWebSocket:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.events.append(data)


def scripted_model(seen: dict[str, Any]) -> FunctionModel:
    """Streams the next SCRIPT step: one step per tool result received so far."""

    async def stream(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        seen["tools"] = sorted(t.name for t in info.function_tools)
        seen["instructions"] = info.instructions or ""
        returns = sum(
            isinstance(p, ToolReturnPart) for m in messages for p in getattr(m, "parts", [])
        )
        step = SCRIPT[min(returns, len(SCRIPT) - 1)]
        if isinstance(step, TextPart):
            yield step.content
        else:
            yield {
                0: DeltaToolCall(
                    name=step.tool_name,
                    json_args=json.dumps(step.args),
                    tool_call_id=f"call_{returns}",
                )
            }

    return FunctionModel(stream_function=stream)


@pytest.mark.anyio
async def test_scripted_run_builds_document_and_streams_a2ui(tmp_path: Path) -> None:
    workspace = tmp_path / str(uuid.uuid4())
    workspace.mkdir()
    deps = Deps(workspace=workspace, a2ui=create_processor(CAPS))
    ws = FakeWebSocket()
    session = AgentSession(ws, user=None)  # type: ignore[arg-type]
    session.deps = deps
    seen: dict[str, Any] = {}
    assistant = get_agent(model_name="openai/unused")
    tool_calls: list[dict[str, Any]] = []

    async with assistant.agent.iter(
        "Write a Q4 report", deps=deps, model=scripted_model(seen)
    ) as run:
        await session._stream_agent_run(run, "Write a Q4 report", tool_calls, [])

    assert run.result is not None and run.result.output == "Your report is ready."
    expected = {
        "ask_user",
        "current_datetime",
        "load_capability",
        "office",
        "office_files",
        "show_document",
        "show_ui",
    }
    if get_diagram_service().available:
        expected |= {"diagram", "diagram_reference", "diagram_source"}
    assert seen["tools"] == sorted(expected)
    assert "# Office documents" in seen["instructions"]
    assert "# Showing UI" in seen["instructions"]
    assert "OfficeDocument" in seen["instructions"]

    # The document exists and holds the batch content.
    assert (workspace / "report.docx").is_file()
    results = {tc["tool_call_id"]: tc for tc in tool_calls}
    outputs = [tc.get("result", "") for tc in results.values()]
    assert any("Q4 Report" in o for o in outputs), outputs
    # Server paths never reach the model.
    assert not any(str(workspace) in o for o in outputs)
    # The guard refused the out-of-workspace image.
    assert any(o.startswith("Refused:") for o in outputs)

    # Two A2UI results: the document card and the valid show_ui; the invalid block came back as an error.
    a2ui_results = [json.loads(o) for o in outputs if o.startswith('{"text"')]
    assert len(a2ui_results) == 2
    doc_surface = a2ui_results[0]["a2ui"][0]["createSurface"]
    assert any(
        c["component"] == "OfficeDocument" and c["file"] == "report.docx"
        for c in doc_surface["components"]
    )
    assert a2ui_results[1]["a2ui"][0]["createSurface"]["surfaceId"] == "next_steps"
    assert any("UI not shown" in o and "Chart" in o for o in outputs)

    # The same payloads were streamed to the browser.
    streamed = [e["data"]["content"] for e in ws.events if e["type"] == "tool_result"]
    assert sum(c.startswith('{"text"') for c in streamed) == 2


@pytest.mark.anyio
async def test_tools_hidden_without_workspace_or_renderer() -> None:
    seen: dict[str, Any] = {}
    assistant = get_agent(model_name="openai/unused")

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen["tools"] = sorted(t.name for t in info.function_tools)
        seen["instructions"] = info.instructions or ""
        return ModelResponse(parts=[TextPart("hi")])

    await assistant.agent.run("hi", deps=Deps(), model=FunctionModel(respond))
    assert "office" not in seen["tools"] and "show_ui" not in seen["tools"]
    assert "# Showing UI" not in seen["instructions"]


@pytest.mark.anyio
async def test_preview_is_rendered_with_csp(tmp_path: Path) -> None:
    service = get_office_service()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    await service.run(workspace, ["create", "deck.pptx"])
    await service.run(
        workspace, ["add", "deck.pptx", "/", "--type", "slide", "--prop", "title=Hello"]
    )
    html = await service.render_preview(workspace, "deck.pptx")
    assert "Content-Security-Policy" in html[:3000]
    assert "Hello" in html
    # Cached until the file changes; the cache never shows up in listings.
    assert [f.name for f in service.list_files(workspace)] == ["deck.pptx"]
    assert await service.render_preview(workspace, "deck.pptx") == html


@pytest.mark.anyio
async def test_extract_text_reads_uploaded_xlsx(tmp_path: Path) -> None:
    service = get_office_service()
    await service.run(tmp_path, ["create", "book.xlsx"])
    await service.run(tmp_path, ["set", "book.xlsx", "/Sheet1/A1", "--prop", "text=Revenue"])
    text = await service.extract_text((tmp_path / "book.xlsx").read_bytes(), "upload.xlsx")
    assert text is not None and "Revenue" in text


@pytest.mark.anyio
async def test_demo_model_builds_report_then_deck_from_ui_action(tmp_path: Path) -> None:
    from app.agents.a2ui import format_ui_action
    from app.agents.demo_model import build_demo_model

    deps = Deps(workspace=tmp_path, a2ui=create_processor(CAPS))
    assistant = get_agent(model_name="openai/unused")
    model = build_demo_model()

    first = await assistant.agent.run("anything", deps=deps, model=model)
    assert "report.docx" in first.output
    assert (tmp_path / "report.docx").is_file()
    ui_returns = [
        p
        for m in first.all_messages()
        for p in getattr(m, "parts", [])
        if isinstance(p, ToolReturnPart) and p.tool_name == "show_ui"
    ]
    assert ui_returns and ui_returns[0].metadata and ui_returns[0].metadata["a2ui"]

    action = {
        "name": "make_slides",
        "surfaceId": "next_steps",
        "context": {"source": "report.docx"},
    }
    second = await assistant.agent.run(
        format_ui_action(action), deps=deps, model=model, message_history=first.all_messages()
    )
    assert "deck.pptx" in second.output
    outline = await get_office_service().run(tmp_path, ["view", "deck.pptx", "outline"])
    assert "4 slides" in outline.output


@pytest.mark.anyio
async def test_review_attacks_do_not_touch_files_outside_the_workspace(tmp_path: Path) -> None:
    from app.services.office import OfficeArgumentError

    service = get_office_service()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    await service.run(outside, ["create", "secret.docx"])
    await service.run(
        outside, ["add", "secret.docx", "/body", "--type", "paragraph", "--prop", "text=TOPSECRET"]
    )
    before = (outside / "secret.docx").read_bytes()
    await service.run(workspace, ["create", "a.docx"])

    attacks = [
        ["create", "--force", "--type", "a.docx", str(outside / "secret.docx")],
        ["view", "--cols", "a.docx", str(outside / "secret.docx"), "text"],
        ["view", "a.docx", "html", "--out:../outside/x.html"],
        [
            "add",
            "a.docx",
            "/body",
            "--type",
            "picture",
            "--prop",
            f"src={outside / 'secret.docx'}\n",
        ],
    ]
    for args in attacks:
        with pytest.raises(OfficeArgumentError):
            await service.run(workspace, args)
    assert (outside / "secret.docx").read_bytes() == before
    assert not (outside / "x.html").exists()


@pytest.mark.anyio
async def test_adversarial_reads_through_batch_props_are_refused(tmp_path: Path) -> None:
    from app.services.office import OfficeArgumentError

    service = get_office_service()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    secret = tmp_path / "secret.md"
    secret.write_text("TOPSECRET")
    await service.run(workspace, ["create", "x.docx"])
    attacks = [
        [{"command": "add", "parent": "/body", "type": "markdown", "props": ["src=../secret.md"]}],
        [{"command": "add", "parent": "/body", "type": "markdown", "Props": {"src": str(secret)}}],
    ]
    for items in attacks:
        with pytest.raises(OfficeArgumentError):
            await service.run(workspace, ["batch", "x.docx", "--commands", json.dumps(items)])
    text = await service.run(workspace, ["view", "x.docx", "text"])
    assert "TOPSECRET" not in text.output


@pytest.mark.anyio
async def test_runs_leave_no_temp_dirs_and_restore_documents_on_timeout(tmp_path: Path) -> None:
    service = get_office_service()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    await service.run(workspace, ["create", "x.docx"])
    await service.run(
        workspace, ["add", "x.docx", "/body", "--type", "paragraph", "--prop", "text=Keep me"]
    )
    before = (workspace / "x.docx").read_bytes()

    cli = service._require_cli()
    original = cli.timeout
    cli.timeout = 0.001  # every run times out → officecli is killed mid-run
    try:
        run = await service.run(
            workspace, ["add", "x.docx", "/body", "--type", "paragraph", "--prop", "text=Lost"]
        )
    finally:
        cli.timeout = original
    assert run.result.timed_out
    assert (workspace / "x.docx").read_bytes() == before
    assert not [p for p in workspace.iterdir() if p.name.startswith(".tmp-")]
    assert [f.name for f in service.list_files(workspace)] == ["x.docx"]


@pytest.mark.anyio
async def test_office_tools_switch_off_hides_tools_and_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "OFFICE_TOOLS_ENABLED", False)
    seen: dict[str, Any] = {}

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen["tools"] = sorted(t.name for t in info.function_tools)
        seen["instructions"] = info.instructions or ""
        return ModelResponse(parts=[TextPart("hi")])

    deps = Deps(workspace=tmp_path, a2ui=create_processor(CAPS))
    await get_agent(model_name="openai/unused").agent.run(
        "hi", deps=deps, model=FunctionModel(respond)
    )
    assert not {"office", "office_files", "show_document"} & set(seen["tools"])
    assert "show_ui" in seen["tools"]
    assert "# Office documents" not in seen["instructions"]
