# Thin session wrapper — the route is lifecycle plumbing only; orchestration lives here.
import asyncio
import contextlib
import json
import logging
from typing import Any, ClassVar
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from pydantic_ai import (
    Agent,
    FinalResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    TextPartDelta,
    ToolCallPartDelta,
)
from pydantic_ai.messages import (
    BinaryContent,
    TextPart,
    ThinkingPart,
    ThinkingPartDelta,
)

from app.agents.a2ui import create_processor, format_ui_action
from app.agents.assistant import Deps, get_agent
from app.api.deps import get_conversation_service
from app.core.config import settings
from app.core.exceptions import AuthorizationError, NotFoundError
from app.db.models.user import User
from app.db.session import get_db_context
from app.services.agent import (
    build_message_history,
    load_conversation_history,
    persist_assistant_turn,
    persist_user_turn,
    send_event,
)
from app.services.file_storage import get_file_storage
from app.services.office import get_office_service
from app.services.pii import PiiUnavailableError, StreamUnmasker, build_guard

logger = logging.getLogger(__name__)

# Upper bound for one user message (characters); larger frames are refused.
MAX_MESSAGE_CHARS = 100_000


def allowed_model(requested: Any) -> str | None:
    """The client's model choice if the server offers it, else None (server default).

    The model list sent to the browser is the allow-list: a client cannot pick
    an arbitrary (expensive) model on the server's API keys.
    """
    if not isinstance(requested, str) or not requested:
        return None
    if requested == settings.AI_MODEL or requested in settings.AI_AVAILABLE_MODELS:
        return requested
    logger.warning("Ignoring model not in AI_AVAILABLE_MODELS: %s", requested[:80])
    return None


class AgentSession:
    """One WebSocket session with the AI agent."""

    # Control frames this session implements, beyond `stop`. Anything else with
    # a `type` is ignored rather than treated as a prompt.
    _HANDLED_FRAME_TYPES: ClassVar[frozenset[str]] = frozenset(
        {"message", "ask_user_response", "a2ui_action"}
    )

    def __init__(
        self,
        websocket: WebSocket,
        user: User,
    ) -> None:
        self.websocket = websocket
        self.user = user
        self.conversation_history: list[dict[str, str]] = []
        self.deps = Deps()
        self.deps.ask_user = self._ask_user
        self.current_conversation_id: str | None = None
        # The conversation ``conversation_history`` belongs to.
        self._history_conversation_id: str | None = None
        self._turn_task: asyncio.Task[None] | None = None
        self._ask_user_future: asyncio.Future[list[dict[str, Any]]] | None = None
        # A2UI processor cache: clients send the same capabilities every turn.
        self._a2ui_caps_key: str | None = None
        # The conversation the PII guard (deps.pii) belongs to.
        self._pii_conversation_id: str | None = None
        # Per-part streaming restorers for the model request being streamed.
        self._unmaskers: dict[tuple[str, int], StreamUnmasker] = {}

    async def handle_frame(self, data: dict[str, Any]) -> None:
        """Dispatch one incoming WebSocket frame.

        A ``stop`` cancels the running turn; an ``ask_user_response`` unblocks a
        paused run; any other control frame is ignored; a bare message starts a
        new turn as a cancellable background task.
        """
        msg_type = data.get("type")

        if msg_type == "stop":
            await self._cancel_turn()
            return

        if msg_type == "ask_user_response":
            fut = self._ask_user_future
            if fut is not None and not fut.done():
                answers = data.get("answers")
                fut.set_result(answers if isinstance(answers, list) else [])
            return

        # A frame carrying a `type` this session does not implement is a control
        # frame, not a prompt — the shared frontend hook emits `resume`
        # regardless of which framework is generated. Falling through would
        # start a turn with an empty message and answer with "Empty message".
        if msg_type is not None and msg_type not in self._HANDLED_FRAME_TYPES:
            logger.debug("Ignoring unsupported control frame: %s", msg_type)
            return

        if self._turn_task is not None and not self._turn_task.done():
            logger.warning("Ignoring message received while a turn is already in progress")
            await send_event(
                self.websocket,
                "busy",
                {"message": "Still working on the previous message. Try again when it finishes."},
            )
            return
        task = asyncio.create_task(self._run_turn(data))
        self._turn_task = task
        task.add_done_callback(self._on_turn_done)

    def _on_turn_done(self, task: asyncio.Task[None]) -> None:
        """Clear the turn slot and surface unexpected crashes."""
        if self._turn_task is task:
            self._turn_task = None
        if not task.cancelled():
            exc = task.exception()
            if isinstance(exc, WebSocketDisconnect):
                logger.info("Client disconnected during agent turn")
            elif exc is not None:
                logger.error("Agent turn task crashed", exc_info=exc)

    async def _run_turn(self, data: dict[str, Any]) -> None:
        """Run one turn, emitting a terminal ``complete`` even when stopped."""
        try:
            await self.process_message(data)
        except asyncio.CancelledError:
            await send_event(
                self.websocket,
                "complete",
                {
                    "conversation_id": self.current_conversation_id,
                    "stopped": True,
                },
            )
            raise
        except WebSocketDisconnect:
            raise
        except Exception:
            # Anything that fails before the agent streams (history load, file
            # checks, a malformed conversation id) still ends the turn for the
            # client, so it never waits forever on "processing".
            logger.exception("Agent turn failed before completing")
            await send_event(
                self.websocket, "error", {"message": "Something went wrong. Please try again."}
            )
            await send_event(
                self.websocket, "complete", {"conversation_id": self.current_conversation_id}
            )

    async def _cancel_turn(self) -> None:
        """Cancel the in-flight turn task and wait for it to unwind."""
        task = self._turn_task
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def shutdown(self) -> None:
        """Cancel any in-flight turn."""
        await self._cancel_turn()

    async def process_message(self, data: dict[str, Any]) -> None:
        """Process one user turn: persist input, run the agent, stream events, persist output."""
        user_message = data.get("message", "")
        if not isinstance(user_message, str):
            user_message = ""
        if len(user_message) > MAX_MESSAGE_CHARS:
            await send_event(
                self.websocket,
                "error",
                {"message": f"Message too long (max {MAX_MESSAGE_CHARS} characters)."},
            )
            return
        file_ids = data.get("file_ids", [])
        if "conversation_id" in data and data.get("conversation_id") is None:
            # An explicit null is the client's "new chat": don't keep writing
            # into the conversation this socket used before.
            self.current_conversation_id = None
        if data.get("type") == "a2ui_action":
            # A button/form on an A2UI surface fired: the action becomes the user turn.
            action = data.get("action")
            user_message = format_ui_action(action) if isinstance(action, dict) else ""
            file_ids = []
        # File ids come from the client: keep only this user's own uploads before
        # they are linked to the message or copied into the document workspace.
        file_ids = await self._owned_file_ids(file_ids)
        self._update_a2ui(data.get("a2ui_capabilities"))

        if not user_message and not file_ids:
            await send_event(self.websocket, "error", {"message": "Empty message"})
            return
        try:
            self.current_conversation_id, newly_created, organization_id = await persist_user_turn(
                self.user,
                user_message,
                file_ids,
                requested_conversation_id=data.get("conversation_id"),
                current_conversation_id=self.current_conversation_id,
            )
        except (NotFoundError, AuthorizationError) as e:
            # A conversation this user may not write to: refuse the turn, so
            # nothing - the prompt or the agent's reply - lands in it.
            await send_event(self.websocket, "error", {"message": e.message})
            return
        if newly_created and self.current_conversation_id:
            await send_event(
                self.websocket,
                "conversation_created",
                {"conversation_id": self.current_conversation_id},
            )
        if self.current_conversation_id != self._history_conversation_id:
            # Another conversation, or this one resumed on a new connection: the
            # model gets its stored history, not the previous conversation's.
            self.conversation_history = (
                await load_conversation_history(
                    self.current_conversation_id, current_prompt=user_message
                )
                if self.current_conversation_id and not newly_created
                else []
            )
            self._history_conversation_id = self.current_conversation_id

        # Never keep a previous conversation's workspace bound to this turn.
        self.deps.workspace = (
            get_office_service().workspace_for(self.current_conversation_id)
            if self.current_conversation_id
            else None
        )

        if self.deps.pii is None or self._pii_conversation_id != self.current_conversation_id:
            # One guard (and encrypted vault) per conversation; None when PII_MODE=off.
            self.deps.pii = build_guard(self.deps.workspace)
            self._pii_conversation_id = self.current_conversation_id

        await send_event(self.websocket, "user_prompt", {"content": user_message})

        try:
            assistant = get_agent(
                model_name=allowed_model(data.get("model")),
                thinking_effort=data.get("thinking_effort"),
            )
            model_history = build_message_history(self.conversation_history)
            user_input = await self._build_multimodal_input(user_message, file_ids)
            if not await self._protect_input(user_input):
                return

            collected_tool_calls: list[dict[str, Any]] = []
            collected_thinking: list[str] = []
            async with assistant.agent.iter(
                user_input, deps=self.deps, message_history=model_history
            ) as agent_run:
                await self._stream_agent_run(
                    agent_run, user_message, collected_tool_calls, collected_thinking
                )

            # The model answered with tokens; history and storage keep real values.
            output = self._restore(agent_run.result.output) if agent_run.result is not None else ""
            # Update in-memory history only after a complete agent run
            if agent_run.result is not None:
                self.conversation_history.append({"role": "user", "content": user_message})
                self.conversation_history.append({"role": "assistant", "content": output})
            assistant_msg_id: str | None = None
            if self.current_conversation_id and agent_run.result is not None:
                assistant_msg_id = await persist_assistant_turn(
                    self.current_conversation_id,
                    output,
                    getattr(assistant, "model_name", None),
                    collected_tool_calls,
                    thinking="".join(collected_thinking) or None,
                )

            if assistant_msg_id:
                await send_event(
                    self.websocket,
                    "message_saved",
                    {
                        "message_id": assistant_msg_id,
                        "conversation_id": self.current_conversation_id,
                    },
                )

            await send_event(
                self.websocket,
                "complete",
                {"conversation_id": self.current_conversation_id},
            )
        except WebSocketDisconnect:
            raise
        except Exception as e:
            logger.exception("Error processing agent request")
            await send_event(self.websocket, "error", {"message": str(e)})

    async def _owned_file_ids(self, file_ids: Any) -> list[str]:
        """The subset of ``file_ids`` that are valid ids of files this user uploaded."""
        if not isinstance(file_ids, list) or not file_ids:
            return []
        valid: list[str] = []
        for fid in file_ids:
            try:
                valid.append(str(UUID(str(fid))))
            except ValueError:
                continue
        if not valid:
            return []
        async with get_db_context() as db:
            files = await get_conversation_service(db).list_attached_files(valid)
        owned = {str(f.id) for f in files if str(f.user_id) == str(self.user.id)}
        dropped = len(valid) - len(owned)
        if dropped:
            logger.warning("Ignoring %d attached file id(s) not owned by the user", dropped)
        return [fid for fid in valid if fid in owned]

    def _restore(self, text: str) -> str:
        """Put real values back into model text (no-op when PII protection is off)."""
        return self.deps.pii.unmask(text) if self.deps.pii is not None and text else text

    def _stream_text(self, kind: str, index: int, chunk: str) -> str:
        guard = self.deps.pii
        if guard is None:
            return chunk
        unmasker = self._unmaskers.setdefault((kind, index), guard.stream())
        return unmasker.feed(chunk)

    async def _flush_streams(self) -> None:
        for (kind, index), unmasker in self._unmaskers.items():
            rest = unmasker.flush()
            if rest:
                event = "text_delta" if kind == "text" else "thinking_delta"
                await send_event(self.websocket, event, {"index": index, "content": rest})
        self._unmaskers = {}

    async def _protect_input(self, user_input: Any) -> bool:
        """Find personal data in this turn's input before the model sees it.

        Returns False (turn refused) only in strict mode when detection cannot run.
        """
        guard = self.deps.pii
        if guard is None:
            return True
        texts = (
            [user_input]
            if isinstance(user_input, str)
            else [p for p in user_input if isinstance(p, str)]
        )
        try:
            await guard.prepare(texts)
        except PiiUnavailableError as e:
            logger.warning("PII protection unavailable, turn refused: %s", e)
            await send_event(
                self.websocket,
                "error",
                {
                    "message": "Personal-data protection is unavailable (local model unreachable), "
                    "so nothing was sent to the model."
                },
            )
            return False
        kinds = guard.tokens_in(" ".join(guard.mask(t) for t in texts))
        images = (
            0
            if isinstance(user_input, str)
            else sum(1 for p in user_input if not isinstance(p, str))
        )
        if kinds or (images and guard.block_images) or guard.degraded:
            await send_event(
                self.websocket,
                "pii_masked",
                {
                    "count": sum(kinds.values()),
                    "kinds": dict(kinds),
                    "images_withheld": images if guard.block_images else 0,
                    "degraded": guard.degraded,
                },
            )
        return True

    def _update_a2ui(self, capabilities: Any) -> None:
        """(Re)negotiate the A2UI processor when the client's capabilities change."""
        key = json.dumps(capabilities, sort_keys=True) if capabilities else None
        if key == self._a2ui_caps_key:
            return
        self._a2ui_caps_key = key
        self.deps.a2ui = create_processor(capabilities)

    async def _ask_user(self, questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Pause the run: ask the client questions and block until they answer.

        Emits an ``ask_user`` event with the whole batch, then awaits a future the
        frame dispatcher completes when the matching ``ask_user_response`` arrives.
        The client returns a list of answers parallel to the questions.
        """
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[list[dict[str, Any]]] = loop.create_future()
        self._ask_user_future = fut
        try:
            await send_event(self.websocket, "ask_user", {"questions": questions})
            return await fut
        finally:
            self._ask_user_future = None

    async def _build_multimodal_input(
        self, user_message: str, file_ids: list[Any]
    ) -> str | list[Any]:
        """Fold attached images and parsed file text into the user message."""
        if not file_ids:
            return user_message

        storage = get_file_storage()
        image_parts: list[BinaryContent] = []
        file_context_parts: list[str] = []
        async with get_db_context() as file_db:
            attached_files = await get_conversation_service(file_db).list_attached_files(file_ids)
            for chat_file in attached_files:
                try:
                    if chat_file.file_type in {"docx", "xlsx", "pptx"} and self.deps.workspace:
                        # Office attachments land in the conversation workspace so the
                        # agent can edit them with OfficeCLI, not just read their text.
                        file_data = await storage.load(chat_file.storage_path)
                        name = get_office_service().import_file(
                            self.deps.workspace, chat_file.filename, file_data
                        )
                        file_context_parts.append(
                            f"\n---\nAttached file `{chat_file.filename}` is in your document "
                            f"workspace as `{name}`."
                            + (
                                f"\n```\n{chat_file.parsed_content}\n```"
                                if chat_file.parsed_content
                                else ""
                            )
                        )
                    elif chat_file.file_type == "image":
                        file_data = await storage.load(chat_file.storage_path)
                        image_parts.append(
                            BinaryContent(data=file_data, media_type=chat_file.mime_type)
                        )
                    elif chat_file.parsed_content:
                        file_context_parts.append(
                            f"\n---\nAttached file: {chat_file.filename}\n```\n{chat_file.parsed_content}\n```"
                        )
                except Exception:
                    logger.warning("Failed to load file %s", chat_file.id, exc_info=True)

        full_text = user_message + "".join(file_context_parts)
        if image_parts:
            return [full_text, *image_parts]
        return full_text

    async def _stream_agent_run(
        self,
        agent_run: Any,
        user_message: str,
        collected_tool_calls: list[dict[str, Any]],
        collected_thinking: list[str],
    ) -> None:
        """Drive the agent_run iterator, dispatching each node to its streaming helper."""
        async for node in agent_run:
            if Agent.is_user_prompt_node(node):
                prompt_text = (
                    node.user_prompt if isinstance(node.user_prompt, str) else user_message
                )
                await send_event(self.websocket, "user_prompt_processed", {"prompt": prompt_text})
            elif Agent.is_model_request_node(node):
                await send_event(self.websocket, "model_request_start", {})
                async with node.stream(agent_run.ctx) as request_stream:
                    await self._stream_request_events(request_stream, collected_thinking)
                await self._flush_streams()
            elif Agent.is_call_tools_node(node):
                await send_event(self.websocket, "call_tools_start", {})
                async with node.stream(agent_run.ctx) as handle_stream:
                    await self._stream_tool_events(handle_stream, collected_tool_calls)
            elif Agent.is_end_node(node) and agent_run.result is not None:
                await send_event(
                    self.websocket,
                    "final_result",
                    {"output": self._restore(agent_run.result.output)},
                )

    async def _stream_request_events(
        self, request_stream: Any, collected_thinking: list[str]
    ) -> None:
        """Forward model-request events (text/thinking/tool deltas + final-result start)."""
        async for event in request_stream:
            if isinstance(event, PartStartEvent):
                await send_event(
                    self.websocket,
                    "part_start",
                    {"index": event.index, "part_type": type(event.part).__name__},
                )
                if isinstance(event.part, TextPart) and event.part.content:
                    await send_event(
                        self.websocket,
                        "text_delta",
                        {
                            "index": event.index,
                            "content": self._stream_text("text", event.index, event.part.content),
                        },
                    )
                elif isinstance(event.part, ThinkingPart) and event.part.content:
                    thinking = self._restore(event.part.content)
                    if collected_thinking:
                        collected_thinking.append(" ")
                    collected_thinking.append(thinking)
                    await send_event(
                        self.websocket,
                        "thinking_delta",
                        {
                            "index": event.index,
                            "content": self._stream_text(
                                "thinking", event.index, event.part.content
                            ),
                        },
                    )
            elif isinstance(event, PartDeltaEvent):
                if isinstance(event.delta, TextPartDelta):
                    await send_event(
                        self.websocket,
                        "text_delta",
                        {
                            "index": event.index,
                            "content": self._stream_text(
                                "text", event.index, event.delta.content_delta
                            ),
                        },
                    )
                elif isinstance(event.delta, ThinkingPartDelta):
                    if event.delta.content_delta:
                        collected_thinking.append(self._restore(event.delta.content_delta))
                        await send_event(
                            self.websocket,
                            "thinking_delta",
                            {
                                "index": event.index,
                                "content": self._stream_text(
                                    "thinking", event.index, event.delta.content_delta
                                ),
                            },
                        )
                elif isinstance(event.delta, ToolCallPartDelta):
                    await send_event(
                        self.websocket,
                        "tool_call_delta",
                        {"index": event.index, "args_delta": event.delta.args_delta},
                    )
            elif isinstance(event, FinalResultEvent):
                await send_event(
                    self.websocket,
                    "final_result_start",
                    {"tool_name": event.tool_name},
                )

    async def _stream_tool_events(
        self,
        handle_stream: Any,
        collected_tool_calls: list[dict[str, Any]],
    ) -> None:
        """Forward tool-call/result events; collect tool calls (with results) for persistence."""
        pending: dict[str, dict[str, Any]] = {}
        async for tool_event in handle_stream:
            if isinstance(tool_event, FunctionToolCallEvent):
                tc = {
                    "tool_call_id": tool_event.part.tool_call_id,
                    "tool_name": tool_event.part.tool_name,
                    "args": self.deps.pii.unmask_obj(
                        tool_event.part.args_as_dict(raise_if_invalid=False)
                    )
                    if self.deps.pii is not None
                    else tool_event.part.args_as_dict(raise_if_invalid=False),
                }
                collected_tool_calls.append(tc)
                pending[tool_event.part.tool_call_id] = tc
                await send_event(self.websocket, "tool_call", tc)
            elif isinstance(tool_event, FunctionToolResultEvent):
                content = str(tool_event.part.content)
                metadata = getattr(tool_event.part, "metadata", None)
                if isinstance(metadata, dict) and metadata.get("a2ui"):
                    # Validated A2UI messages ride along in the result (the model only
                    # saw the short confirmation). The frontend renders them; persisting
                    # them in the result lets reloaded conversations render them again.
                    content = json.dumps({"text": content, "a2ui": metadata["a2ui"]})
                tc = pending.get(tool_event.tool_call_id)
                if tc is not None:
                    tc["result"] = content
                await send_event(
                    self.websocket,
                    "tool_result",
                    {
                        "tool_call_id": tool_event.tool_call_id,
                        "content": content,
                    },
                )
