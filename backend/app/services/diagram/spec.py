"""Diagram types, spec sanitising and condensed Archify v3.3.0 authoring rules."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from app.services.diagram.errors import DiagramSpecError

DiagramType = Literal[
    "architecture",
    "workflow",
    "sequence",
    "dataflow",
    "lifecycle",
    "erd",
    "class",
    "tree",
    "timeline",
    "waterfall",
]


@dataclass(frozen=True)
class TypeInfo:
    use: str
    example: str
    notes: str


DIAGRAM_TYPES: dict[str, TypeInfo] = {
    "architecture": TypeInfo(
        "Components, services, trust boundaries, infrastructure; what a system is made of.",
        "web-app.architecture.json",
        'Use top-level "layout": {"mode": "auto"} and omit pos, row, col and size on components; the '
        "renderer places them. Lead with the main user journey; keep relationship labels short "
        "(action or protocol). Boundaries (kind region or security-group) wrap only real members.",
    ),
    "workflow": TypeInfo(
        "Processes, approval gates, tool calls, runbooks, CI/CD; step-by-step plans.",
        "agent-tool-call.workflow.json",
        "Use schema_version 2. Omit meta.viewBox, node width, yOffset and route controls; the compiler "
        "measures and routes. A top-to-bottom chain is successive steps in one lane and column.",
    ),
    "sequence": TypeInfo(
        "API call chains, request lifecycles, async traces and returns; back-and-forth between parties.",
        "cache-miss-request.sequence.json",
        "Omit meta.viewBox and meta.column_fit. Self-messages are not supported: put a participant's "
        "internal action in a note on a real message. Below a note leave 44px (one line) to 66px "
        "(three lines) before the next message's y.",
    ),
    "dataflow": TypeInfo(
        "Pipelines, ETL/ELT, lineage, governance, consumers; where money or documents go.",
        "product-analytics.dataflow.json",
        "2-5 stages, rows 0-4, omit meta.viewBox. Every flow needs a label of at most ~17 characters "
        "(CJK counts double); put detail in cards. variant: default = data, emphasis = primary data, "
        "security = policy/PII, dashed = async batch.",
    ),
    "lifecycle": TypeInfo(
        "State/status transitions, retries, waiting and terminal states.",
        "deployment-release.lifecycle.json",
        "Use schema_version 3: list the happy path in mainPath and author every transition, the main "
        "path included; the renderer places states. Keep transition labels short; a recoverable "
        "failure needs a real transition back.",
    ),
    "erd": TypeInfo(
        "Tables/entities, columns, primary/foreign/unique keys and cardinality.",
        "orders.erd.json",
        "List every column in entities[].attributes with its SQL type. key takes a role or a list "
        '(a junction column is ["pk", "fk"]); every fk needs references like "orders.id". Tag tables '
        "by domain and place each domain in one rectangle of row/col cells (one domain per column "
        "reads best). Over ~8 tables, keep it dense and simple.",
    ),
    "class": TypeInfo(
        "Classes, interfaces, selected members and the relationships between types.",
        "payments.class.json",
        "Omit meta.viewBox; keep the grid to three columns (four only for narrow types) and add rows "
        "instead.",
    ),
    "tree": TypeInfo(
        "Single-parent containment: module trees, capability or feature breakdowns, org charts.",
        "payment-platform.tree.json",
        'Set layout.direction "right" for a repository/directory tree; keep the default "down" for '
        "a shallow, balanced breakdown.",
    ),
    "timeline": TypeInfo(
        "When things happened: incident reviews, release histories, timestamped events in lanes.",
        "payment-incident.timeline.json",
        "Follow the example's field shape; times are on a proportional clock.",
    ),
    "waterfall": TypeInfo(
        "Where the time went: span durations, overlap and nesting of one request or agent run.",
        "checkout-request.waterfall.json",
        "Follow the example's field shape; spans share one time axis.",
    ),
}

# Link and evidence fields that only make sense for a repository-backed diagram
# viewed from disk. On the server they would point the viewer at other files
# (or, for brand URLs, make the renderer fetch remote images), so they are
# removed before rendering and left out of the reference the model reads.
_DROP_KEYS = frozenset({"sources", "repository", "href", "drilldowns", "parentHref"})
# Free-form reader data (message/flow samples): never interpreted as links.
_OPAQUE_KEYS = frozenset({"payload", "translations"})
# Set by the server on every render.
_SERVER_META = frozenset({"output", "quality_profile", "feedback_links"})

MAX_SPEC_CHARS = 150_000
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_COMMON_REF_RE = re.compile(r"common\.schema\.json#/\$defs/([A-Za-z0-9_]+)")
_LOCAL_REF_RE = re.compile(r"^#/\$defs/([A-Za-z0-9_]+)$")


def diagram_name(name: str) -> str:
    """Base name for a diagram's files: ``<name>.html``, ``<name>.svg``, ``<name>.archify.json``."""
    stem = (name or "").strip()
    for suffix in (".archify.json", ".html", ".svg", ".json"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if not _NAME_RE.match(stem):
        raise DiagramSpecError(
            message=f"'{name}' is not a usable diagram name. Use a short plain name such as "
            "'checkout-flow' (letters, digits, - and _; no folders or extension)."
        )
    return stem


def _bundled_brand(value: Any) -> bool:
    """A brand that names a bundled mark (e.g. "postgresql"), not a remote image."""
    return isinstance(value, str) and 0 < len(value) <= 80 and "://" not in value


def _strip(node: Any, removed: set[str]) -> None:
    if isinstance(node, dict):
        for key in list(node):
            if key in _DROP_KEYS:
                node.pop(key)
                removed.add(key)
            elif key == "brand" and not _bundled_brand(node[key]):
                node.pop(key)
                removed.add("brand (remote image)")
            elif key not in _OPAQUE_KEYS:
                _strip(node[key], removed)
    elif isinstance(node, list):
        for item in node:
            _strip(item, removed)


def prepare_spec(
    spec: Any,
    *,
    diagram_type: str,
    name: str,
    title: str | None,
    quality: str,
    schema_version: int | None,
) -> tuple[dict[str, Any], list[str]]:
    """Validate the envelope, remove link fields and set server-owned meta.

    Returns the spec to render and the names of removed fields.
    """
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except json.JSONDecodeError as e:
            raise DiagramSpecError(message=f"The spec is not valid JSON: {e}") from None
    if not isinstance(spec, dict):
        raise DiagramSpecError(message="The spec must be a JSON object.")
    if len(json.dumps(spec, ensure_ascii=False)) > MAX_SPEC_CHARS:
        raise DiagramSpecError(
            message="The spec is too large. Split it into an overview and focused diagrams."
        )
    spec = json.loads(json.dumps(spec))  # private deep copy
    removed: set[str] = set()
    _strip(spec, removed)

    meta = spec.get("meta")
    if meta is None:
        meta = spec["meta"] = {}
    if not isinstance(meta, dict):
        raise DiagramSpecError(message="meta must be an object with at least a title.")
    if title:
        meta["title"] = title
    if not isinstance(meta.get("title"), str) or not meta["title"].strip():
        raise DiagramSpecError(
            message="Give the diagram a title (meta.title or the title argument)."
        )
    meta["output"] = f"{name}.html"
    meta["quality_profile"] = quality
    meta["feedback_links"] = False  # no footer links to the Archify project

    spec["diagram_type"] = diagram_type
    if "schema_version" not in spec and schema_version is not None:
        spec["schema_version"] = schema_version
    return spec, sorted(removed)


# ----------------------------------------------------------------- reference


def _prune_schema(node: Any) -> Any:
    """Drop removed fields and server-owned meta from a schema the model reads."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in {"$schema", "$id"}:
                continue
            if key == "properties" and isinstance(value, dict):
                out[key] = {
                    k: _prune_schema(v)
                    for k, v in value.items()
                    if k not in _DROP_KEYS and k not in _SERVER_META and k != "brand"
                }
            elif key == "required" and isinstance(value, list):
                out[key] = [v for v in value if v not in _SERVER_META]
            else:
                out[key] = _prune_schema(value)
        return out
    if isinstance(node, list):
        return [_prune_schema(v) for v in node]
    return node


def _refs(node: Any, pattern: re.Pattern[str]) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                match = pattern.search(value)
                if match:
                    found.add(match.group(1))
            else:
                found |= _refs(value, pattern)
    elif isinstance(node, list):
        for value in node:
            found |= _refs(value, pattern)
    return found


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def load_example(package_dir: Path, diagram_type: str) -> dict[str, Any]:
    info = DIAGRAM_TYPES[diagram_type]
    example = json.loads((package_dir / "examples" / info.example).read_text(encoding="utf-8"))
    _strip(example, set())
    for key in _SERVER_META:
        example.get("meta", {}).pop(key, None)
    return example


def build_reference(package_dir: Path, diagram_type: str) -> str:
    """Schema, shared definitions and an example for one diagram type."""
    info = DIAGRAM_TYPES[diagram_type]
    schemas = package_dir / "schemas"
    schema = _prune_schema(
        json.loads((schemas / f"{diagram_type}.schema.json").read_text(encoding="utf-8"))
    )
    common = json.loads((schemas / "common.schema.json").read_text(encoding="utf-8"))["$defs"]
    wanted = _refs(schema, _COMMON_REF_RE)
    defs: dict[str, Any] = {}
    while wanted:
        name = wanted.pop()
        if name in defs or name not in common or name in _DROP_KEYS:
            continue
        defs[name] = _prune_schema(common[name])
        wanted |= _refs(defs[name], _LOCAL_REF_RE) - defs.keys()
    example = load_example(package_dir, diagram_type)
    return "\n\n".join(
        [
            f"# {diagram_type} diagram\nUse for: {info.use}",
            f"## Rules\n{info.notes}\n"
            "- The example shows field shape only: use fresh ids, wording and facts from this conversation.\n"
            "- Set meta.locale to the conversation's language (en, ko, ja, zh-CN, es, ...).\n"
            "- Read the schema before adding any optional field; omit optional presentation fields "
            "(subtitle, viewBox, visual_preset, via, labelAt) unless needed.\n"
            "- The server sets meta.output and the quality profile, and removes source links, "
            "drill-down links and remote brand images.",
            f"## Schema ({diagram_type}.schema.json)\n{_compact(schema)}",
            f"## Shared definitions (common.schema.json#/$defs)\n{_compact(defs)}",
            f"## Example\n{_compact(example)}",
        ]
    )


# --------------------------------------------------------------- diagnostics


def format_failure(receipt: dict[str, Any] | None, fallback: str) -> str:
    """Turn a failed Archify receipt into a short, actionable message for the model."""
    if not receipt:
        return fallback.strip()[:2000] or "The renderer failed without output."
    lines: list[str] = []
    stage = receipt.get("stage")
    diagnostics = receipt.get("diagnostics")
    if isinstance(diagnostics, list) and diagnostics:
        for diag in diagnostics[:20]:
            if not isinstance(diag, dict) or diag.get("severity") == "info":
                continue
            subject = diag.get("subject") if isinstance(diag.get("subject"), dict) else {}
            where = subject.get("path") or subject.get("identity") or ""
            line = f"- [{diag.get('code', 'error')}] {diag.get('message', '')}"
            if where and str(where) not in line:
                line += f" (at {where})"
            evidence = diag.get("evidence") if isinstance(diag.get("evidence"), dict) else {}
            allowed = evidence.get("allowedValues")
            if isinstance(allowed, list) and allowed:
                line += f" Allowed: {', '.join(map(str, allowed[:30]))}."
            fixes = diag.get("supportedFixes")
            if isinstance(fixes, list) and fixes:
                line += f" Fix: {'; '.join(map(str, fixes[:3]))}."
            lines.append(line)
    if not lines:
        lines.append(str(receipt.get("error") or "unknown error"))
    header = f"Stage: {stage}" if stage else ""
    return "\n".join([header, *lines]).strip()[:6000]


def collect_warnings(receipt: dict[str, Any] | None) -> list[str]:
    """Warnings from a passing receipt, worth fixing on the next revision."""
    if not receipt:
        return []
    found: list[str] = []
    for diag in receipt.get("diagnostics") or []:
        if isinstance(diag, dict) and diag.get("severity") == "warning":
            found.append(f"[{diag.get('code', 'warning')}] {diag.get('message', '')}")
    return found[:10]
