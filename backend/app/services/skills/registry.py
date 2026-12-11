"""Bundled and user skill registry (Phase 1, F1, PD-12, PD-17)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.core.config import settings
from app.services.kordoc import kordoc_status
from app.services.office import resolve_binary
from app.services.skills.loader import ParsedSkill, parse_skill_file

# PD-12: Archify is excluded from runner extensions in every build.
_EXCLUDED_BUNDLED_SKILLS = frozenset({"archify"})

SkillStatus = Literal["available", "disabled", "missing"]


@dataclass(frozen=True)
class SkillInfo:
    id: str
    name: str
    description: str
    source: Literal["bundled", "imported", "discovered"]
    source_path: str | None
    enabled: bool
    status: SkillStatus
    toggle_readonly: bool
    requires_tool: str | None
    body_path: Path


def bundled_skills_root() -> Path:
    return Path(__file__).resolve().parents[3] / "skills"


def _bundled_availability(
    skill_id: str, *, browser_installed: bool
) -> tuple[SkillStatus, bool, str | None]:
    """Return ``(status, toggle_readonly, requires_tool)`` per Spec Review Rules 2 & 4."""
    if skill_id == "officecli" or skill_id.startswith("officecli-"):
        if not settings.OFFICE_TOOLS_ENABLED:
            return "disabled", True, "officecli"
        if resolve_binary(settings.OFFICECLI_BIN) is None:
            return "missing", True, "officecli"
        return "available", False, "officecli"
    if skill_id == "kordoc":
        if not settings.KORDOC_ENABLED:
            return "disabled", True, "kordoc"
        found, _ = kordoc_status()
        if not found:
            return "missing", True, "kordoc"
        return "available", False, "kordoc"
    if skill_id == "ego-browser":
        if not browser_installed:
            return "missing", True, "browser"
        return "available", False, "browser"
    return "available", False, None


def list_bundled_skills(
    *,
    disabled_extensions: set[str] | frozenset[str] = frozenset(),
    browser_installed: bool = True,
) -> list[SkillInfo]:
    """Enumerate bundled POOKA skills, excluding archify (PD-12)."""
    root = bundled_skills_root()
    if not root.is_dir():
        return []
    results: list[SkillInfo] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.is_symlink():
            continue
        skill_id = entry.name
        if skill_id in _EXCLUDED_BUNDLED_SKILLS:
            continue
        skill_file = entry / "SKILL.md"
        parsed = parse_skill_file(skill_id, skill_file)
        if parsed is None:
            continue
        status, toggle_readonly, req_tool = _bundled_availability(
            skill_id, browser_installed=browser_installed
        )
        enabled = (
            status == "available"
            and skill_id not in disabled_extensions
            and f"skill:{skill_id}" not in disabled_extensions
        )
        results.append(
            SkillInfo(
                id=parsed.id,
                name=parsed.name,
                description=parsed.description,
                source="bundled",
                source_path=None,
                enabled=enabled,
                status=status,
                toggle_readonly=toggle_readonly,
                requires_tool=req_tool,
                body_path=parsed.path,
            )
        )
    return results


def load_skill_body(skill_id: str, available_skills: list[SkillInfo]) -> ParsedSkill | None:
    """Return full parsed skill content only if ``skill_id`` is currently enabled."""
    match = next((s for s in available_skills if s.id == skill_id and s.enabled), None)
    if match is None:
        return None
    return parse_skill_file(match.id, match.body_path)


def build_skill_catalog_instructions(
    enabled_skills: list[SkillInfo], *, pinned_skill_ids: list[str] | None = None
) -> str:
    """Build compact runner instructions describing available skills and `/` pinned skills."""
    if not enabled_skills:
        return ""
    lines = [
        "Available POOKA skills (call `load_skill` with the skill id before following its workflow):"
    ]
    for skill in enabled_skills:
        lines.append(f"- {skill.id}: {skill.description}")
    if pinned_skill_ids:
        valid = [sid for sid in pinned_skill_ids if any(s.id == sid for s in enabled_skills)]
        if valid:
            lines.append(
                "The user explicitly selected these skills for this turn (call `load_skill` for each): "
                + ", ".join(valid)
            )
    return "\n".join(lines)
