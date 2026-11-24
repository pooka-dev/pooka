"""A scripted, key-free model that walks through the OfficeCLI + A2UI flow.

Set ``AI_MODEL=demo`` (development only) to try the stack without an LLM API
key: the "model" builds a Word report with the real `office` tool, shows it
with `show_document`, offers next steps with `show_ui`, and answers the
"Make slides" button by building a PowerPoint deck (and "Show how this works"
by drawing an architecture diagram with `diagram`). It is also what the
end-to-end tests drive. It is not an LLM — it ignores what you type.
"""

import json
from collections.abc import AsyncIterator

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

_REPORT = json.dumps(
    [
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Q4 Business Review", "style": "Title"},
        },
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Highlights", "style": "Heading1"},
        },
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {
                "text": "Revenue grew 25% quarter over quarter, driven by the new self-serve plan."
            },
        },
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Churn fell to 2.1%, the lowest in two years."},
        },
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Next quarter", "style": "Heading1"},
        },
        {
            "command": "add",
            "parent": "/body",
            "type": "paragraph",
            "props": {"text": "Expand to two new markets and ship the analytics add-on."},
        },
    ]
)

_DECK = json.dumps(
    [
        {
            "command": "add",
            "parent": "/",
            "type": "slide",
            "props": {"title": "Q4 Business Review"},
        },
        {"command": "add", "parent": "/", "type": "slide", "props": {"title": "Revenue +25% QoQ"}},
        {
            "command": "add",
            "parent": "/",
            "type": "slide",
            "props": {"title": "Churn down to 2.1%"},
        },
        {
            "command": "add",
            "parent": "/",
            "type": "slide",
            "props": {"title": "Next quarter: two new markets"},
        },
    ]
)

_NEXT_STEPS_UI = """surface("next_steps")
root = Card(Column([
  Text("### What next?"),
  Text("Pick a follow-up and I will build it from the report."),
  Row([
    Button(Text("Make slides"), action=Event("make_slides", {source: "report.docx"}, userMessage="Turn the report into slides")),
    Button(Text("Show how this works"), action=Event("draw_architecture", {}, userMessage="Draw how this demo works")),
    Button(Text("Done for now"), action=Event("finish", {}, userMessage="That's all, thanks"))
  ])
]))"""

_ARCHITECTURE = {
    "schema_version": 1,
    "diagram_type": "architecture",
    "meta": {"title": "How this demo works", "locale": "en"},
    "layout": {"mode": "auto"},
    "components": [
        {"id": "browser", "type": "frontend", "label": "Chat UI", "sublabel": "Next.js + A2UI"},
        {"id": "agent", "type": "backend", "label": "Agent", "sublabel": "FastAPI + PydanticAI"},
        {"id": "officecli", "type": "backend", "label": "OfficeCLI", "sublabel": "docx/xlsx/pptx"},
        {"id": "archify", "type": "backend", "label": "Archify", "sublabel": "diagrams"},
        {
            "id": "workspace",
            "type": "database",
            "label": "Workspace",
            "sublabel": "per conversation",
        },
    ],
    "connections": [
        {"from": "browser", "to": "agent", "label": "WebSocket"},
        {"from": "agent", "to": "officecli", "label": "office"},
        {"from": "agent", "to": "archify", "label": "diagram"},
        {"from": "officecli", "to": "workspace", "label": "writes"},
        {"from": "archify", "to": "workspace", "label": "writes"},
    ],
    "boundaries": [
        {
            "kind": "security-group",
            "label": "Backend",
            "wraps": ["agent", "officecli", "archify", "workspace"],
        }
    ],
}

_Step = tuple[str, dict[str, object]] | str

_REPORT_SCRIPT: list[_Step] = [
    ("office", {"args": ["create", "report.docx", "--locale", "en-US"]}),
    ("office", {"args": ["batch", "report.docx", "--commands", _REPORT]}),
    ("office", {"args": ["view", "report.docx", "outline"]}),
    (
        "show_document",
        {"file": "report.docx", "title": "Q4 Business Review", "summary": "Your report is ready."},
    ),
    ("show_ui", {"payload": _NEXT_STEPS_UI}),
    "I wrote **report.docx** with the highlights and next-quarter plan. Preview it above or pick a follow-up.",
]

_DECK_SCRIPT: list[_Step] = [
    ("office", {"args": ["create", "deck.pptx", "--locale", "en-US"]}),
    ("office", {"args": ["batch", "deck.pptx", "--commands", _DECK]}),
    ("show_document", {"file": "deck.pptx", "title": "Q4 Business Review — slides"}),
    "Here is **deck.pptx**, four slides built from the report.",
]

_DIAGRAM_SCRIPT: list[_Step] = [
    (
        "diagram",
        {
            "diagram_type": "architecture",
            "spec": _ARCHITECTURE,
            "name": "how-it-works",
            "summary": "The agent drives OfficeCLI and Archify; files land in this conversation's workspace.",
        },
    ),
    "That's the setup: one agent, two document engines, one workspace per conversation.",
]

_NO_DIAGRAMS = (
    "The diagram tools are not installed on this server (run `make archify`, needs Node.js 18+)."
)

_FINISH: list[_Step] = [
    "Great — the files stay in this conversation's workspace whenever you need them."
]

_NO_TOOLS = (
    "This is the scripted demo model. It needs the document tools (install officecli with "
    "`make officecli`) and the web chat UI to show what it can do."
)


def _last_prompt_and_progress(messages: list[ModelMessage]) -> tuple[str, int]:
    """Text of the latest user prompt and how many tool results followed it."""
    prompt, progress = "", 0
    for message in messages:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if isinstance(part, UserPromptPart):
                content = part.content
                prompt = (
                    content
                    if isinstance(content, str)
                    else next((c for c in content if isinstance(c, str)), "")
                )
                progress = 0
            elif isinstance(part, ToolReturnPart):
                progress += 1
    return prompt, progress


def _next_step(messages: list[ModelMessage], info: AgentInfo) -> _Step:
    prompt, progress = _last_prompt_and_progress(messages)
    tools = {t.name for t in info.function_tools}
    if not {"office", "show_document"} <= tools:
        return _NO_TOOLS
    if prompt.startswith("[UI action: make_slides]"):
        script = _DECK_SCRIPT
    elif prompt.startswith("[UI action: draw_architecture]"):
        if "diagram" not in tools:
            return _NO_DIAGRAMS
        script = _DIAGRAM_SCRIPT
    elif prompt.startswith("[UI action: finish]"):
        script = _FINISH
    else:
        script = _REPORT_SCRIPT
    # Skip UI steps the client cannot render.
    steps = [s for s in script if isinstance(s, str) or s[0] in tools]
    return steps[min(progress, len(steps) - 1)]


def _call_id(messages: list[ModelMessage], name: str) -> str:
    return f"demo_{name}_{sum(len(getattr(m, 'parts', [])) for m in messages)}"


def _respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    step = _next_step(messages, info)
    if isinstance(step, str):
        return ModelResponse(parts=[TextPart(step)])
    name, args = step
    return ModelResponse(parts=[ToolCallPart(name, args, tool_call_id=_call_id(messages, name))])


async def _stream(
    messages: list[ModelMessage], info: AgentInfo
) -> AsyncIterator[str | DeltaToolCalls]:
    step = _next_step(messages, info)
    if isinstance(step, str):
        for word in step.split(" "):
            yield word + " "
        return
    name, args = step
    yield {
        0: DeltaToolCall(
            name=name, json_args=json.dumps(args), tool_call_id=_call_id(messages, name)
        )
    }


def build_demo_model() -> FunctionModel:
    return FunctionModel(_respond, stream_function=_stream, model_name="demo")
