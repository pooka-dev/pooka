"""Safe SKILL.md frontmatter and body parser (Phase 1, F1/F8)."""

import re
from dataclasses import dataclass
from pathlib import Path

_MAX_SKILL_BYTES = 128 * 1024
_FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)


@dataclass(frozen=True)
class ParsedSkill:
    id: str
    name: str
    description: str
    body: str
    path: Path


def _parse_frontmatter(raw: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, _, value = stripped.partition(":")
        key = key.strip().lower()
        val = value.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key in {"name", "description"} and val:
            meta[key] = val
    return meta


def parse_skill_file(skill_id: str, path: Path) -> ParsedSkill | None:
    """Load one SKILL.md file within size bounds; return None if unreadable or invalid."""
    try:
        if not path.is_file() or path.is_symlink():
            return None
        size = path.stat().st_size
        if size <= 0 or size > _MAX_SKILL_BYTES:
            return None
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    match = _FRONTMATTER.match(raw)
    if match:
        meta = _parse_frontmatter(match.group(1))
        body = raw[match.end() :].strip()
    else:
        meta = {}
        body = raw.strip()

    name = meta.get("name") or skill_id
    description = meta.get("description") or ""
    if not description:
        for line in body.splitlines():
            clean = line.strip().lstrip("#").strip()
            if clean:
                description = clean[:180]
                break
    return ParsedSkill(
        id=skill_id,
        name=name,
        description=description,
        body=body,
        path=path,
    )
