"""A2UI (https://a2ui.org, Apache-2.0) — let the agent answer with native UI.

The agent writes UI in an A2UI inference format (Express by default) and hands
it to the ``show_ui`` tool. The tool compiles it into A2UI v1.0 messages and
validates them against the catalogs this client renders; on error the model
gets the validator's message back and retries. Validated messages travel to
the browser in the tool result, where ``@a2ui/react`` renders them.

Catalogs:
* the A2UI basic catalog (Text, Column, Card, Button, TextField, …);
* ``catalogs/office_v1.json`` — the ``OfficeDocument`` component, implemented
  by the frontend, that previews a workspace document.
"""

import json
import logging
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from a2ui.core import A2uiError
from a2ui.core.basic_catalog.v1_0 import BasicCatalog
from a2ui.inference_formats import DirectJsonFormatFactory, ExpressFormatFactory, to_message_dicts
from a2ui.parser import A2uiPart
from a2ui.parser.response_part import RawA2uiPart, RawResponsePart
from a2ui.processor import A2uiGenerator, A2uiRequestProcessor, CatalogConfig

from app.core.config import settings

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "1.0"
OFFICE_CATALOG_PATH = Path(__file__).parent / "catalogs" / "office_v1.json"
OFFICE_CATALOG_ID = json.loads(OFFICE_CATALOG_PATH.read_text())["catalogId"]
BASIC_CATALOG_ID = BasicCatalog().catalog_id

# One tool call = one fresh surface (chat mode), so the model only needs the
# messages that create and fill a surface.
_ALLOWED_MESSAGES = ["createSurface", "updateComponents", "updateDataModel"]

__all__ = [
    "BASIC_CATALOG_ID",
    "OFFICE_CATALOG_ID",
    "PROTOCOL_VERSION",
    "A2uiError",
    "compile_ui",
    "create_processor",
    "document_surface",
    "format_ui_action",
]


@lru_cache
def _generator(inference_format: str) -> A2uiGenerator:
    factory = (
        DirectJsonFormatFactory(allowed_messages=_ALLOWED_MESSAGES)
        if inference_format == "json"
        else ExpressFormatFactory(allowed_messages=_ALLOWED_MESSAGES)
    )
    return A2uiGenerator(
        [CatalogConfig(BasicCatalog()), CatalogConfig.from_path(str(OFFICE_CATALOG_PATH))],
        inference_format_factory=factory,
    )


def create_processor(capabilities: Any) -> A2uiRequestProcessor | None:
    """Negotiate a processor for the renderer capabilities a client sent.

    Returns None when A2UI is disabled, the client sent no capabilities (e.g.
    an API client without a renderer) or they name none of our catalogs.
    """
    if not settings.A2UI_ENABLED or not capabilities:
        return None
    try:
        return _generator(settings.A2UI_INFERENCE_FORMAT).create_processor(capabilities)
    except A2uiError as e:
        logger.info("A2UI disabled for this request: %s", e)
        return None


def compile_ui(processor: A2uiRequestProcessor, payload: str) -> list[dict[str, Any]]:
    """Compile and validate one UI payload into A2UI wire messages.

    Accepts the block with or without its sentinel tags. Raises ``A2uiError``
    with a model-readable message when the payload is invalid.
    """
    text = payload.strip()
    if not processor.parser.has_format_content(text, complete=True):
        text = processor.parser.wrap([RawResponsePart(part=RawA2uiPart(a2ui_raw=text))])
    messages: list[dict[str, Any]] = []
    for part in processor.parse_response(text):
        if isinstance(part, A2uiPart):
            messages.extend(to_message_dicts(part.a2ui))
    if not messages:
        raise A2uiError("The payload contained no UI. Pass one A2UI block that defines `root`.")
    if not any("createSurface" in m for m in messages):
        raise A2uiError(
            'Each show_ui call must create a new surface (start the block with surface("<id>")).'
        )
    return messages


def document_surface(
    file: str, title: str | None = None, summary: str | None = None
) -> list[dict[str, Any]]:
    """A ready-made surface: optional summary text + an OfficeDocument card."""
    surface_id = f"doc_{uuid.uuid4().hex[:10]}"
    children = []
    components: list[dict[str, Any]] = [
        {"id": "root", "component": "Column", "@catalogId": BASIC_CATALOG_ID, "children": children},
    ]
    if summary:
        children.append("summary")
        components.append(
            {"id": "summary", "component": "Text", "@catalogId": BASIC_CATALOG_ID, "text": summary}
        )
    children.append("document")
    doc: dict[str, Any] = {
        "id": "document",
        "component": "OfficeDocument",
        "@catalogId": OFFICE_CATALOG_ID,
    }
    doc["file"] = file
    if title:
        doc["title"] = title
    components.append(doc)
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


def format_ui_action(action: dict[str, Any]) -> str:
    """Turn an A2UI action from the browser into the user turn the model reads."""
    name = str(action.get("name") or "action")
    lines = [f"[UI action: {name}]"]
    user_message = action.get("userMessage")
    if isinstance(user_message, str) and user_message.strip():
        lines.append(user_message.strip())
    context = action.get("context")
    if isinstance(context, dict) and context:
        for key, value in context.items():
            rendered = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            lines.append(f"- {key}: {rendered}")
    surface = action.get("surfaceId")
    if surface:
        lines.append(f"(from surface {surface})")
    return "\n".join(lines)[:8000]
