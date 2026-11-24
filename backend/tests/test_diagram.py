"""Archify diagrams: spec sanitising, rendering, the agent tools and the viewer preview.

Tests that render need Node.js and the pinned package (`make archify`) and skip without them.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agents import assistant as assistant_mod
from app.agents.a2ui import BASIC_CATALOG_ID, OFFICE_CATALOG_ID, create_processor
from app.agents.assistant import Deps, get_agent
from app.core.config import settings
from app.services.diagram import DiagramSpecError, get_diagram_service
from app.services.diagram.spec import (
    build_reference,
    diagram_name,
    format_failure,
    prepare_spec,
)
from app.services.office import OfficeService

needs_archify = pytest.mark.skipif(
    not get_diagram_service().available, reason="Archify not installed (make archify)"
)

CAPS = {"1.0": {"supportedCatalogIds": [BASIC_CATALOG_ID, OFFICE_CATALOG_ID]}}


def architecture_spec(**meta: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "diagram_type": "architecture",
        "meta": {"title": "Checkout", **meta},
        "layout": {"mode": "auto"},
        "components": [
            {"id": "web", "type": "frontend", "label": "Web app"},
            {"id": "api", "type": "backend", "label": "API"},
            {"id": "db", "type": "database", "label": "Orders DB", "brand": "postgresql"},
        ],
        "connections": [
            {"from": "web", "to": "api", "label": "HTTPS"},
            {"from": "api", "to": "db", "label": "SQL"},
        ],
    }


@pytest.fixture(autouse=True)
def _no_provider_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        assistant_mod,
        "_build_model",
        lambda name: FunctionModel(lambda m, i: ModelResponse(parts=[])),
    )


# --------------------------------------------------------------- spec / names


@pytest.mark.parametrize("name", ["checkout-flow", "Flow_2", "a", "checkout-flow.html", "x.svg"])
def test_diagram_name_accepts_plain_names(name: str) -> None:
    assert diagram_name(name) == name.removesuffix(".html").removesuffix(".svg")


@pytest.mark.parametrize("name", ["", "../x", "a/b", ".hidden", "-x", "a b", "x" * 65, "é"])
def test_diagram_name_refuses_paths_and_odd_names(name: str) -> None:
    with pytest.raises(DiagramSpecError):
        diagram_name(name)


def test_prepare_spec_strips_links_and_sets_server_meta() -> None:
    spec = architecture_spec(
        output="../../escape.html", repository={"url": "x", "revision": "0" * 40}
    )
    spec["meta"]["parentHref"] = "parent.html"
    spec["components"][0].update(
        href="other.html",
        sources=[{"path": "app/main.py"}],
        drilldowns=[{"href": "d.html", "label": "D"}],
    )
    spec["components"][1]["brand"] = {"url": "https://evil.example/x.png", "sha256": "0" * 64}
    spec["components"].append(
        {"id": "cdn", "type": "cloud", "label": "CDN", "brand": "https://evil.example/logo.png"}
    )

    prepared, removed = prepare_spec(
        spec,
        diagram_type="architecture",
        name="checkout",
        title=None,
        quality="standard",
        schema_version=1,
    )

    text = json.dumps(prepared)
    for key in ("href", "sources", "drilldowns", "parentHref", "repository", "evil.example"):
        assert key not in text
    assert prepared["meta"]["output"] == "checkout.html"
    assert prepared["meta"]["quality_profile"] == "standard"
    assert prepared["meta"]["feedback_links"] is False
    assert prepared["components"][2]["brand"] == "postgresql"  # bundled mark kept
    assert set(removed) >= {"href", "sources", "repository", "brand (remote image)"}
    # The caller's object is untouched.
    assert spec["meta"]["output"] == "../../escape.html"


def test_prepare_spec_keeps_payload_samples_verbatim() -> None:
    spec = {
        "schema_version": 1,
        "meta": {"title": "Flow"},
        "flows": [{"from": "a", "to": "b", "label": "x", "payload": {"sample": {"href": "kept"}}}],
    }
    prepared, removed = prepare_spec(
        spec, diagram_type="dataflow", name="f", title=None, quality="standard", schema_version=1
    )
    assert prepared["flows"][0]["payload"]["sample"] == {"href": "kept"}
    assert removed == []


def test_prepare_spec_title_json_string_and_defaults() -> None:
    raw = json.dumps({"meta": {}, "components": []})
    prepared, _ = prepare_spec(
        raw,
        diagram_type="architecture",
        name="a",
        title="Given",
        quality="showcase",
        schema_version=1,
    )
    assert prepared["meta"]["title"] == "Given"
    assert prepared["diagram_type"] == "architecture"
    assert prepared["schema_version"] == 1


@pytest.mark.parametrize(
    "spec",
    ["not json", [], {"meta": "x"}, {"meta": {}}, {"meta": {"title": "t"}, "x": "y" * 160_000}],
)
def test_prepare_spec_refuses_bad_envelopes(spec: Any) -> None:
    with pytest.raises(DiagramSpecError):
        prepare_spec(
            spec,
            diagram_type="architecture",
            name="a",
            title=None,
            quality="standard",
            schema_version=1,
        )


def test_format_failure_lists_path_allowed_values_and_fix() -> None:
    receipt = {
        "ok": False,
        "stage": "render",
        "error": "schema validation failed",
        "diagnostics": [
            {
                "code": "schema/enum",
                "severity": "error",
                "message": "/components/1/type must be equal to one of the allowed values",
                "subject": {"path": "/components/1/type", "identity": "b"},
                "evidence": {"allowedValues": ["frontend", "backend"]},
                "supportedFixes": ["choose one of the allowed values"],
            }
        ],
    }
    text = format_failure(receipt, "")
    assert "Stage: render" in text
    assert "[schema/enum]" in text and "Allowed: frontend, backend." in text
    assert "Fix: choose one of the allowed values." in text
    assert format_failure(None, "boom") == "boom"


# ------------------------------------------------------------------ rendering


@needs_archify
@pytest.mark.parametrize("diagram_type", ["architecture", "sequence", "erd", "lifecycle"])
def test_reference_has_schema_and_example_without_link_fields(diagram_type: str) -> None:
    service = get_diagram_service()
    text = service.reference(diagram_type)
    assert "## Schema" in text and "## Example" in text
    assert len(text) < 20_000
    for key in ('"sources"', '"repository"', '"drilldowns"', '"parentHref"', '"feedback_links"'):
        assert key not in text
    assert build_reference(service._require_cli().package_dir, diagram_type) == text


@needs_archify
@pytest.mark.anyio
async def test_render_writes_viewer_svg_and_spec_into_workspace(tmp_path: Path) -> None:
    service = get_diagram_service()
    result = await service.render(
        tmp_path, "architecture", architecture_spec(output="../../escape.html"), "checkout"
    )
    assert result.ok, result.message
    assert (result.html, result.svg) == ("checkout.html", "checkout.svg")
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "checkout.archify.json",
        "checkout.html",
        "checkout.svg",
    ]
    assert not (tmp_path.parent / "escape.html").exists()
    html = (tmp_path / "checkout.html").read_text()
    assert "Orders DB" in html and "<svg" in (tmp_path / "checkout.svg").read_text()[:2000]
    saved = json.loads(service.saved_spec(tmp_path, "checkout.html"))
    assert saved["meta"]["output"] == "checkout.html"


@needs_archify
@pytest.mark.anyio
async def test_render_failure_returns_diagnostics_and_writes_nothing(tmp_path: Path) -> None:
    spec = architecture_spec()
    spec["components"][1]["type"] = "mainframe"
    result = await get_diagram_service().render(tmp_path, "architecture", spec, "broken")
    assert not result.ok
    assert "/components/1/type" in result.message and "backend" in result.message
    assert list(tmp_path.iterdir()) == []  # no files, no leftover temp dirs


@needs_archify
@pytest.mark.anyio
async def test_render_timeout_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = get_diagram_service()
    monkeypatch.setattr(service._require_cli(), "timeout", 0.001)
    result = await service.render(tmp_path, "architecture", architecture_spec(), "slow")
    assert not result.ok and "timed out" in result.message
    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_html_preview_is_served_with_csp_even_without_officecli(tmp_path: Path) -> None:
    office = OfficeService(
        binary=None,
        workspace_root=tmp_path,
        timeout=5,
        max_output_chars=1000,
        allow_remote=False,
        max_file_bytes=1024 * 1024,
    )
    (tmp_path / "flow.html").write_text("<!doctype html><html><head><title>x</title></head></html>")
    html = await office.render_preview(tmp_path, "flow.html")
    assert html.index("Content-Security-Policy") < html.index("<title>")


# ---------------------------------------------------------------------- agent


def _respond_with(steps: list[ToolCallPart | TextPart], seen: dict[str, Any]) -> FunctionModel:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen["tools"] = sorted(t.name for t in info.function_tools)
        seen["instructions"] = info.instructions or ""
        returns = [
            p for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)
        ]
        seen["returns"] = returns
        return ModelResponse(parts=[steps[min(len(returns), len(steps) - 1)]])

    return FunctionModel(respond)


@needs_archify
@pytest.mark.anyio
async def test_agent_draws_and_shows_a_diagram(tmp_path: Path) -> None:
    bad = architecture_spec()
    bad["connections"][0]["to"] = 42
    steps: list[ToolCallPart | TextPart] = [
        ToolCallPart("diagram_reference", {"diagram_type": "architecture"}),
        ToolCallPart("diagram", {"diagram_type": "architecture", "spec": bad, "name": "checkout"}),
        ToolCallPart(
            "diagram",
            {
                "diagram_type": "architecture",
                "spec": architecture_spec(),
                "name": "checkout",
                "title": "Checkout system",
                "summary": "How an order is stored.",
            },
        ),
        ToolCallPart("diagram_source", {"name": "checkout"}),
        TextPart("Here is the diagram."),
    ]
    seen: dict[str, Any] = {}
    deps = Deps(workspace=tmp_path, a2ui=create_processor(CAPS))
    result = await get_agent(model_name="openai/unused").agent.run(
        "Draw our checkout system", deps=deps, model=_respond_with(steps, seen)
    )

    assert result.output == "Here is the diagram."
    assert {"diagram", "diagram_reference", "diagram_source"} <= set(seen["tools"])
    assert "# Diagrams" in seen["instructions"]
    reference, failed, shown, source = seen["returns"]
    assert "## Schema" in reference.content
    assert (
        failed.content.startswith("Diagram not rendered") and "/connections/0/to" in failed.content
    )
    assert "now shown to the user" in shown.content
    assert str(tmp_path) not in shown.content
    surface = shown.metadata["a2ui"][0]["createSurface"]
    card = next(c for c in surface["components"] if c["component"] == "Diagram")
    assert card == {
        "id": "diagram",
        "component": "Diagram",
        "@catalogId": OFFICE_CATALOG_ID,
        "file": "checkout.html",
        "image": "checkout.svg",
        "title": "Checkout system",
    }
    assert json.loads(source.content)["meta"]["title"] == "Checkout system"


@pytest.mark.anyio
async def test_archify_switch_off_hides_tools_guidance_and_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ARCHIFY_ENABLED", False)
    seen: dict[str, Any] = {}
    agent = get_agent(model_name="openai/unused").agent
    await agent.run(
        "hi",
        deps=Deps(workspace=tmp_path, a2ui=create_processor(CAPS)),
        model=_respond_with([TextPart("hi")], seen),
    )
    assert not {"diagram", "diagram_reference", "diagram_source"} & set(seen["tools"])
    assert "# Diagrams" not in seen["instructions"]
    assert "archify" in assistant_mod._hidden_skills(
        Path(assistant_mod.__file__).parents[2] / "skills"
    )


@pytest.mark.anyio
async def test_missing_renderer_hides_tools_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ARCHIFY_DIR", str(tmp_path / "nowhere"))
    monkeypatch.setattr(settings, "NODE_BIN", str(tmp_path / "no-node"))
    get_diagram_service.cache_clear()
    seen: dict[str, Any] = {}
    await get_agent(model_name="openai/unused").agent.run(
        "hi", deps=Deps(workspace=tmp_path), model=_respond_with([TextPart("hi")], seen)
    )
    assert "diagram" not in seen["tools"]
    assert "diagram renderer is not installed" in seen["instructions"]


@needs_archify
@pytest.mark.anyio
async def test_demo_model_draws_its_architecture_from_ui_action(tmp_path: Path) -> None:
    from app.agents.a2ui import format_ui_action
    from app.agents.demo_model import build_demo_model

    deps = Deps(workspace=tmp_path, a2ui=create_processor(CAPS))
    result = await get_agent(model_name="openai/unused").agent.run(
        format_ui_action({"name": "draw_architecture", "surfaceId": "next_steps", "context": {}}),
        deps=deps,
        model=build_demo_model(),
    )
    assert "one workspace per conversation" in result.output
    assert {"how-it-works.html", "how-it-works.svg"} <= {p.name for p in tmp_path.iterdir()}
