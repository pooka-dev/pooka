"""Gateway tools for artifacts (`create_artifact`) and A2UI (`show_ui`) (Phase 2, F2)."""

import json
import uuid
from pathlib import Path
from typing import Any
from uuid import UUID

from app.core.config import settings
from app.db.session import get_db_context
from app.services.artifacts.service import ArtifactKind, save_artifact_version
from app.services.tool_gateway.types import ToolDefinition


def _build_show_ui_messages(title: str, blocks: list[Any]) -> list[dict[str, Any]]:
    """Compile structured ``show_ui`` blocks into A2UI v1.0 wire messages."""
    # The A2UI runtime loads only when a card is built, keeping desktop startup lean.
    from app.agents.a2ui import BASIC_CATALOG_ID, PROTOCOL_VERSION

    surface_id = f"ui_{uuid.uuid4().hex[:10]}"
    child_ids: list[str] = ["title"]
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Column",
            "@catalogId": BASIC_CATALOG_ID,
            "children": child_ids,
        },
        {
            "id": "title",
            "component": "Text",
            "@catalogId": BASIC_CATALOG_ID,
            "text": f"### {title}",
        },
    ]
    for idx, block in enumerate(blocks[:20]):
        block_id = f"block_{idx}"
        if isinstance(block, dict):
            heading = str(block.get("title") or block.get("label") or "").strip()
            body = str(
                block.get("text") or block.get("value") or block.get("content") or ""
            ).strip()
            items = block.get("items")
            lines: list[str] = []
            if heading:
                lines.append(f"**{heading}**")
            if body:
                lines.append(body)
            if isinstance(items, list):
                for item in items[:20]:
                    lines.append(f"- {item}")
            rendered = "\n".join(lines) if lines else json.dumps(block, ensure_ascii=False)
        else:
            rendered = str(block)
        child_ids.append(block_id)
        components.append(
            {
                "id": block_id,
                "component": "Text",
                "@catalogId": BASIC_CATALOG_ID,
                "text": rendered,
            }
        )
    return [
        {
            "version": PROTOCOL_VERSION,
            "createSurface": {
                "surfaceId": surface_id,
                "catalogId": BASIC_CATALOG_ID,
                "components": components,
            },
        }
    ]


def build_artifact_tools(*, room: UUID, workspace_dir: Path | None) -> list[ToolDefinition]:
    tools: list[ToolDefinition] = []

    if workspace_dir is not None:

        async def _create_artifact(args: dict[str, Any]) -> str:
            title = str(args.get("title") or "").strip()
            kind = str(args.get("kind") or "markdown").strip().lower()
            content = args.get("content")
            if not title or not isinstance(content, str):
                raise ValueError("결과물 제목과 내용이 필요합니다.")
            raw_id = args.get("artifact_id")
            art_id = UUID(str(raw_id)) if raw_id else None
            async with get_db_context() as db:
                art, ver = await save_artifact_version(
                    db,
                    room=room,
                    workspace=workspace_dir,
                    title=title,
                    kind=kind,
                    data=content.encode("utf-8"),
                    artifact_id=art_id,
                    origin="assistant",
                )
            return json.dumps(
                {
                    "artifact_id": str(art.id),
                    "title": art.title,
                    "kind": art.kind,
                    "version": ver.version,
                },
                ensure_ascii=False,
            )

        tools.append(
            ToolDefinition(
                name="create_artifact",
                description=(
                    "Create or update a versioned artifact (html, markdown, mermaid, svg, react, text) "
                    "shown in the right panel. html and react artifacts run their scripts in an "
                    "isolated offline frame: no network requests, no external scripts or libraries, "
                    "no browser storage, alert/confirm/prompt, pop-ups, form submission or navigation. "
                    "A react artifact is one JSX file whose default export is a single component; it "
                    "may import only from 'react', 'react/jsx-runtime', 'react-dom', 'react-dom/client', "
                    "'recharts' (charts) and 'lucide-react' (icons), and may use Tailwind CSS utility "
                    "classes in className without importing anything. A new version in another kind "
                    "becomes a new artifact."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "Artifact display title"},
                        "kind": {
                            "type": "string",
                            "enum": ["html", "markdown", "mermaid", "svg", "react", "text"],
                        },
                        "content": {"type": "string", "description": "Full artifact source text"},
                        "artifact_id": {
                            "type": "string",
                            "description": "Existing artifact UUID when creating a new version",
                        },
                    },
                    "required": ["title", "kind", "content"],
                    "additionalProperties": False,
                },
                kind="local_write",
                connector_id="pooka-artifacts",
                connector_name="결과물",
                handler=_create_artifact,
            )
        )

    if settings.A2UI_ENABLED:

        async def _show_ui(args: dict[str, Any]) -> str:
            title = str(args.get("title") or "AI가 만든 화면").strip()
            blocks = args.get("blocks")
            if not isinstance(blocks, list) or not blocks:
                raise ValueError("화면에 표시할 블록이 필요합니다.")
            messages = _build_show_ui_messages(title, blocks)
            return json.dumps(
                {
                    "text": title,
                    "a2ui": messages,
                },
                ensure_ascii=False,
            )

        tools.append(
            ToolDefinition(
                name="show_ui",
                description="Render a structured interactive A2UI card inside the chat stream (summary, metrics, checklist, or comparison).",
                input_schema={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "blocks": {
                            "type": "array",
                            "items": {"type": "object"},
                            "maxItems": 20,
                        },
                    },
                    "required": ["title", "blocks"],
                    "additionalProperties": False,
                },
                kind="local_read",
                connector_id="pooka-a2ui",
                connector_name="AI가 만든 화면",
                handler=_show_ui,
            )
        )

    return tools


__all__ = ["ArtifactKind", "build_artifact_tools"]
