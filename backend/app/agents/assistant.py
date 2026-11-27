import logging
import shutil
import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from a2ui.core import A2uiError
from a2ui.processor import A2uiRequestProcessor
from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.capabilities import (
    ReinjectSystemPrompt,
    Thinking,
)
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    SystemPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.settings import ModelSettings
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.workspaces import ReadOnlyWorkspace, WindowsWorkspaceBackend, Workspace
from pydantic_ai_harness import Skills
from pydantic_ai_skills import SkillsCapability

from app.agents.a2ui import compile_ui, diagram_surface, document_surface
from app.agents.pii_capability import PiiCapability
from app.agents.prompts import DEFAULT_SYSTEM_PROMPT
from app.agents.prompts_office import (
    A2UI_GUIDANCE,
    DIAGRAM_GUIDANCE,
    DIAGRAM_UNAVAILABLE,
    OFFICE_GUIDANCE,
    OFFICE_REMOTE_DISABLED,
    OFFICE_UNAVAILABLE,
    PII_GUIDANCE,
)
from app.agents.tools.ask_user_tool import MAX_QUESTIONS, QuestionItem, format_answers
from app.agents.tools.office import check_document, list_workspace, run_office_command
from app.agents.utils import get_current_datetime
from app.core.config import settings
from app.services.diagram import (
    DiagramSpecError,
    DiagramType,
    DiagramUnavailableError,
    get_diagram_service,
)
from app.services.office import get_office_service
from app.services.pii import PiiGuard

logger = logging.getLogger(__name__)


def _build_model(
    model_name: str,
) -> "OpenAIResponsesModel | AnthropicModel | GoogleModel | OpenRouterModel":
    """Dispatch to the right pydantic-ai Model for ``model_name``.

    Multi-provider deployments accept any model name from any installed SDK.
    Routing is done by name prefix:
      - openai/gpt-*, openai/o*, openai/text-* → OpenAI
      - anthropic/claude-*                      → Anthropic
      - google/gemini-*                         → Google
      - openrouter/<provider>/<model>           → OpenRouter
      - bare names (no slash) → fall back to OpenAI for backwards compat.
    """
    name = model_name or settings.AI_MODEL
    lowered = name.lower()
    if lowered == "demo":
        # Scripted walkthrough of the document + UI tools; no API key needed.
        if settings.ENVIRONMENT not in ("local", "development"):
            raise ValueError(
                "The scripted 'demo' model only runs with ENVIRONMENT=local or development."
            )
        from app.agents.demo_model import build_demo_model

        return build_demo_model()  # type: ignore[return-value]
    if "/" in lowered:
        prefix, _, rest = lowered.partition("/")
        if prefix == "openai":
            return OpenAIResponsesModel(
                rest, provider=OpenAIProvider(api_key=settings.OPENAI_API_KEY)
            )
        if prefix == "anthropic":
            return AnthropicModel(rest)
        if prefix == "google":
            return GoogleModel(rest, provider=GoogleProvider(api_key=settings.GOOGLE_API_KEY))
        if prefix == "openrouter":
            return OpenRouterModel(
                rest, provider=OpenRouterProvider(api_key=settings.OPENROUTER_API_KEY)
            )
    # Bare model name — best-effort sniff by family.
    if lowered.startswith(("claude-", "claude/")):
        return AnthropicModel(name.removeprefix("claude/"))
    if lowered.startswith("gemini"):
        return GoogleModel(name, provider=GoogleProvider(api_key=settings.GOOGLE_API_KEY))
    return OpenAIResponsesModel(name, provider=OpenAIProvider(api_key=settings.OPENAI_API_KEY))


AskUserCallback = Callable[[list[dict[str, Any]]], Awaitable[list[dict[str, Any]]]]


@dataclass
class Deps:
    """Dependencies passed to tools via RunContext."""

    user_id: str | None = None
    user_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    ask_user: AskUserCallback | None = None
    # Conversation document workspace (OfficeCLI tools); None outside a conversation.
    workspace: Path | None = None
    # A2UI processor negotiated from the client's renderer capabilities; None
    # when the client renders no A2UI (the `show_ui` tool is then hidden).
    a2ui: A2uiRequestProcessor | None = None
    # Personal-data guard for this conversation; None when PII_MODE=off.
    pii: PiiGuard | None = None


async def _needs_workspace(
    ctx: RunContext[Deps], tool_def: ToolDefinition
) -> ToolDefinition | None:
    """Offer document tools only when enabled, officecli is installed and a workspace exists."""
    if not settings.OFFICE_TOOLS_ENABLED or ctx.deps.workspace is None:
        return None
    return tool_def if get_office_service().available else None


def _diagrams_on() -> bool:
    return settings.ARCHIFY_ENABLED and get_diagram_service().available


def _office_on() -> bool:
    return settings.OFFICE_TOOLS_ENABLED and get_office_service().available


async def _needs_diagrams(ctx: RunContext[Deps], tool_def: ToolDefinition) -> ToolDefinition | None:
    """Offer diagram tools only when enabled, Archify is installed and a workspace exists."""
    if ctx.deps.workspace is None:
        return None
    return tool_def if _diagrams_on() else None


def _hidden_skills(skills_dir: Path) -> list[str]:
    """Skills for tools this server has switched off or not installed."""
    names = [p.parent.name for p in skills_dir.glob("*/SKILL.md")]
    hidden: list[str] = []
    if not settings.KORDOC_ENABLED:
        hidden.append("kordoc")
    if not shutil.which("ego-browser"):
        hidden.append("ego-browser")
    if not _office_on():
        hidden += [n for n in names if n.startswith("officecli")]
    if not _diagrams_on():
        hidden += [n for n in names if n == "archify"]
    return hidden


async def _needs_a2ui(ctx: RunContext[Deps], tool_def: ToolDefinition) -> ToolDefinition | None:
    """Offer `show_ui` only to clients that render A2UI."""
    return tool_def if ctx.deps.a2ui is not None else None


class AssistantAgent:
    def __init__(
        self,
        model_name: str | None = None,
        temperature: float | None = None,
        system_prompt: str | None = None,
        thinking_effort: str | None = None,
    ):
        self.model_name = model_name or settings.AI_MODEL
        # ``temperature`` stays ``None`` when caller didn't set it — don't fall
        # back to settings.AI_TEMPERATURE here. Reasoning/o-series models
        # (gpt-5.5, o1, …) reject the parameter entirely, so we only forward
        # it to the model when explicitly requested.
        self.temperature = temperature
        self.thinking_effort = (
            thinking_effort
            if thinking_effort is not None
            else (settings.AI_THINKING_EFFORT if settings.AI_THINKING_ENABLED else None)
        )
        self.system_prompt = system_prompt or DEFAULT_SYSTEM_PROMPT
        self._agent: Agent[Deps, str] | None = None

    def _create_agent(self) -> Agent[Deps, str]:
        model = _build_model(self.model_name)

        capabilities: list[Any] = [ReinjectSystemPrompt()]
        if self.thinking_effort:
            capabilities.append(Thinking(effort=self.thinking_effort))  # ty: ignore[invalid-argument-type]

        # The unified ``Thinking()`` capability enables reasoning, but for the
        # OpenAI Responses API it sets only the effort — not the *summary*
        # field that controls whether the model streams reasoning summaries
        # back to the client. Without ``openai_reasoning_summary`` set, the
        # model reasons internally and we never see ThinkingPart events.
        # ``openai_*``-prefixed fields on TypedDict settings are silently
        # ignored by other providers, so this is safe to apply unconditionally.
        model_settings: ModelSettings = ModelSettings()
        if self.temperature is not None:
            model_settings["temperature"] = self.temperature
        if self.thinking_effort:
            model_settings["openai_reasoning_summary"] = "auto"  # type: ignore[typeddict-unknown-key]  # ty: ignore[invalid-key]

        if settings.PII_MODE != "off":
            capabilities.append(PiiCapability())

        skills_dir = Path(__file__).parent.parent.parent / "skills"
        if skills_dir.exists():
            hidden = _hidden_skills(skills_dir)
            if sys.platform == "win32":
                # SkillsCapability uses a POSIX backend. Provide only a read-only source for bundled instructions.
                workspace = ReadOnlyWorkspace(Workspace(WindowsWorkspaceBackend(skills_dir)))
                capabilities.append(
                    Skills(
                        ".",
                        workspace=workspace,
                        exclude=hidden,
                        unknown_names="skip",
                        read_files=False,
                    )
                )
            else:
                capabilities.append(SkillsCapability(skills_dir, exclude=hidden, scripts=False))

        agent = Agent[Deps, str](
            model=model,
            model_settings=model_settings,
            system_prompt=self.system_prompt,
            capabilities=capabilities,
        )

        @agent.instructions
        def capability_instructions(ctx: RunContext[Deps]) -> str:
            """Per-request guidance for the document and UI tools this turn can use."""
            sections: list[str] = []
            if ctx.deps.pii is not None:
                sections.append(PII_GUIDANCE)
            if ctx.deps.workspace is not None and settings.OFFICE_TOOLS_ENABLED:
                if get_office_service().available:
                    sections.append(OFFICE_GUIDANCE)
                    if not settings.OFFICE_ALLOW_REMOTE_RESOURCES:
                        sections.append(OFFICE_REMOTE_DISABLED)
                else:
                    sections.append(OFFICE_UNAVAILABLE)
            if ctx.deps.workspace is not None and settings.ARCHIFY_ENABLED:
                sections.append(DIAGRAM_GUIDANCE if _diagrams_on() else DIAGRAM_UNAVAILABLE)
            if ctx.deps.a2ui is not None:
                sections.append(A2UI_GUIDANCE)
                sections.append(ctx.deps.a2ui.prompt_snippet)
            return "\n\n".join(sections)

        self._register_tools(agent)
        self._register_document_tools(agent)
        self._register_diagram_tools(agent)

        return agent

    def _register_tools(self, agent: Agent[Deps, str]) -> None:
        @agent.tool_plain
        def current_datetime() -> dict[str, str]:
            """Get the current date and time.

            Use this tool when you need to know the current date or time.
            """
            return get_current_datetime()

        @agent.tool
        async def ask_user(ctx: RunContext[Deps], questions: list[QuestionItem]) -> str:
            """Ask the user one or more questions and wait for their answers.

            Use this when a decision or missing detail would materially change what
            you do next and you can't reasonably assume it. You may pass several
            questions at once — the user answers them one after another and you get
            all the answers back together (good for an intake/setup flow). You can
            also call this again later to follow up on what they said. Prefer
            answering directly when the request is already clear.

            Args:
                questions: The questions to ask. Each has the question text, optional
                    suggested `options`, and `allow_custom` (whether a free-form
                    answer is allowed, default True).

            Returns:
                The user's answers as a Q/A transcript, with skipped questions marked.
            """
            if ctx.deps.ask_user is None:
                return (
                    "User interaction is unavailable here; proceed with a reasonable "
                    "assumption and state it briefly."
                )
            if not questions:
                return "No questions were provided."
            payload = [q.model_dump() for q in questions[:MAX_QUESTIONS]]
            answers = await ctx.deps.ask_user(payload)
            return format_answers(payload, answers)

    def _register_document_tools(self, agent: Agent[Deps, str]) -> None:
        """OfficeCLI document tools + A2UI `show_ui`."""

        @agent.tool(prepare=_needs_workspace, sequential=True)
        async def office(ctx: RunContext[Deps], args: list[str]) -> str:
            """Run one OfficeCLI command in this conversation's document workspace.

            Pass the arguments you would type after `officecli`, one list item per
            argument, e.g. ["add", "report.docx", "/body", "--type", "paragraph",
            "--prop", "text=Hello"]. Supports create, view, get, query, set, add,
            remove, move, swap, batch, dump, import, merge, validate, raw, raw-set,
            add-part and help. Use ["help", "<docx|xlsx|pptx>", "<element>"] to look
            up properties before guessing.

            Args:
                args: The command and its arguments, without the `officecli` prefix.

            Returns:
                The command output (JSON when you pass --json), or why it was refused.
            """
            assert ctx.deps.workspace is not None
            return await run_office_command(get_office_service(), ctx.deps.workspace, args)

        @agent.tool(prepare=_needs_workspace)
        async def office_files(ctx: RunContext[Deps]) -> str:
            """List the files in this conversation's document workspace (newest first)."""
            assert ctx.deps.workspace is not None
            return list_workspace(get_office_service(), ctx.deps.workspace)

        @agent.tool(prepare=_needs_workspace)
        async def show_document(
            ctx: RunContext[Deps], file: str, title: str | None = None, summary: str | None = None
        ) -> ToolReturn | str:
            """Show a finished workspace document to the user: live preview + download button.

            Call this once a .docx/.xlsx/.pptx is ready (and again after later revisions).

            Args:
                file: Workspace file name, e.g. report.docx.
                title: Optional heading for the preview card.
                summary: Optional one or two sentences shown above the preview.
            """
            assert ctx.deps.workspace is not None
            error = check_document(get_office_service(), ctx.deps.workspace, file)
            if error:
                return error
            messages = document_surface(file, title=title, summary=summary)
            if ctx.deps.a2ui is None:
                return f"{file} is ready in the workspace; the user can download it from the files panel."
            return ToolReturn(
                return_value=f"{file} is now shown to the user with a preview and a download button.",
                metadata={"a2ui": messages},
            )

        @agent.tool(prepare=_needs_a2ui)
        async def show_ui(ctx: RunContext[Deps], payload: str) -> ToolReturn | str:
            """Render native UI for the user from one A2UI block (see "Showing UI").

            Args:
                payload: One UI block in the notation from the instructions, with or
                    without its sentinel tags. It must create a new surface.

            Returns:
                A confirmation, or the validator's error to fix before calling again.
            """
            assert ctx.deps.a2ui is not None
            try:
                messages = compile_ui(ctx.deps.a2ui, payload)
            except A2uiError as e:
                return f"UI not shown — the block is invalid: {e}\nFix it and call show_ui again."
            surfaces = [m["createSurface"]["surfaceId"] for m in messages if "createSurface" in m]
            return ToolReturn(
                return_value=f"Shown to the user: surface {', '.join(surfaces)}.",
                metadata={"a2ui": messages},
            )

    def _register_diagram_tools(self, agent: Agent[Deps, str]) -> None:
        """Archify diagram tools (see the `archify` skill for authoring guidance)."""

        @agent.tool(prepare=_needs_diagrams)
        async def diagram_reference(ctx: RunContext[Deps], diagram_type: DiagramType) -> str:
            """Get the JSON schema, authoring rules and an example for one diagram type.

            Call this before writing a spec for `diagram`.

            Args:
                diagram_type: architecture, workflow, sequence, dataflow, lifecycle, erd,
                    class, tree, timeline or waterfall.
            """
            try:
                return get_diagram_service().reference(diagram_type)
            except (DiagramSpecError, DiagramUnavailableError) as e:
                return e.message

        # Sequential: two parallel renders of one name could mix their .html and .svg.
        @agent.tool(prepare=_needs_diagrams, sequential=True)
        async def diagram(
            ctx: RunContext[Deps],
            diagram_type: DiagramType,
            spec: dict[str, Any],
            name: str,
            title: str | None = None,
            summary: str | None = None,
        ) -> ToolReturn | str:
            """Validate and render a diagram, then show it to the user.

            Produces <name>.html (interactive viewer) and <name>.svg (image) in the
            conversation workspace. Rendering the same name again replaces the diagram.

            Args:
                diagram_type: The diagram type whose schema the spec follows.
                spec: The complete diagram JSON (schema_version, diagram_type, meta, ...)
                    as described by diagram_reference.
                name: Short file name without extension, e.g. checkout-flow.
                title: Diagram title (overrides meta.title).
                summary: Optional one or two sentences shown above the diagram.

            Returns:
                What was rendered, or the validator's errors to fix before calling again.
            """
            assert ctx.deps.workspace is not None
            try:
                result = await get_diagram_service().render(
                    ctx.deps.workspace, diagram_type, spec, name, title
                )
            except DiagramSpecError as e:
                return f"Diagram not rendered: {e.message}"
            except DiagramUnavailableError as e:
                return f"Diagrams are unavailable: {e.message}"
            if not result.ok or result.html is None:
                return (
                    "Diagram not rendered. Fix exactly these problems and call diagram again:\n"
                    + result.message
                )
            files = result.html + (f" and {result.svg}" if result.svg else "")
            notes: list[str] = []
            if result.removed:
                notes.append("Removed (not supported here): " + ", ".join(result.removed) + ".")
            if result.warnings:
                notes.append("Warnings:\n" + "\n".join(f"- {w}" for w in result.warnings))
            if ctx.deps.a2ui is None:
                return "\n".join(
                    [f"Rendered {files}; the user can open them from the files panel.", *notes]
                )
            return ToolReturn(
                return_value="\n".join(
                    [f"Rendered {files}; the diagram is now shown to the user.", *notes]
                ),
                metadata={
                    "a2ui": diagram_surface(
                        result.html, image=result.svg, title=title, summary=summary
                    )
                },
            )

        @agent.tool(prepare=_needs_diagrams)
        async def diagram_source(ctx: RunContext[Deps], name: str) -> str:
            """Get the JSON spec an existing diagram was rendered from, to revise it.

            Args:
                name: The diagram's name, e.g. checkout-flow (or checkout-flow.html).
            """
            assert ctx.deps.workspace is not None
            try:
                return get_diagram_service().saved_spec(ctx.deps.workspace, name)
            except DiagramSpecError as e:
                return e.message

    @staticmethod
    def _build_model_history(
        history: list[dict[str, str]] | None,
    ) -> list[ModelRequest | ModelResponse]:
        model_history: list[ModelRequest | ModelResponse] = []
        for msg in history or []:
            if msg["role"] == "user":
                model_history.append(ModelRequest(parts=[UserPromptPart(content=msg["content"])]))
            elif msg["role"] == "assistant":
                model_history.append(ModelResponse(parts=[TextPart(content=msg["content"])]))
            elif msg["role"] == "system":
                model_history.append(ModelRequest(parts=[SystemPromptPart(content=msg["content"])]))
        return model_history

    @property
    def agent(self) -> Agent[Deps, str]:
        if self._agent is None:
            self._agent = self._create_agent()
        return self._agent

    async def run(
        self,
        user_input: str,
        history: list[dict[str, str]] | None = None,
        deps: Deps | None = None,
    ) -> tuple[str, list[ToolCallPart | ToolReturnPart], Deps]:
        agent_deps = deps if deps is not None else Deps()

        logger.info("Running agent with user input: %s...", user_input[:100])
        result = await self.agent.run(
            user_input,
            deps=agent_deps,
            message_history=self._build_model_history(history),
        )

        tool_events: list[ToolCallPart | ToolReturnPart] = []
        for message in result.all_messages():
            if hasattr(message, "parts"):
                for part in message.parts:
                    if isinstance(part, (ToolCallPart, ToolReturnPart)):
                        tool_events.append(part)

        logger.info("Agent run complete. Output length: %s chars", len(result.output))

        return result.output, tool_events, agent_deps

    async def iter(
        self,
        user_input: str,
        history: list[dict[str, str]] | None = None,
        deps: Deps | None = None,
    ) -> AsyncGenerator[Any, None]:
        agent_deps = deps if deps is not None else Deps()

        async with self.agent.iter(
            user_input,
            deps=agent_deps,
            message_history=self._build_model_history(history),
        ) as run:
            async for event in run:
                yield event


def get_agent(
    model_name: str | None = None,
    thinking_effort: str | None = None,
    temperature: float | None = None,
) -> AssistantAgent:
    return AssistantAgent(
        model_name=model_name,
        thinking_effort=thinking_effort,
        temperature=temperature,
    )


async def run_agent(
    user_input: str,
    history: list[dict[str, str]],
    deps: Deps | None = None,
) -> tuple[str, list[ToolCallPart | ToolReturnPart], Deps]:
    agent = get_agent()
    return await agent.run(user_input, history, deps)
