"""Built-in POOKA local gateway tools (Phase 1: load_skill, workspace_*, office, kordoc)."""

import asyncio
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from app.core.config import settings
from app.services.chat_workspace import (
    folder_lock,
    record_backup_origin,
    record_chat_owned_file,
    unique_backup_path,
)
from app.services.kordoc import kordoc_status
from app.services.office import resolve_binary
from app.services.office.guard import safe_workspace_name
from app.services.skills.registry import SkillInfo, load_skill_body
from app.services.tool_gateway.types import ToolDefinition

_MAX_READ_BYTES = 256 * 1024
_MAX_WRITE_BYTES = 4 * 1024 * 1024
_MAX_KORDOC_BYTES = 50 * 1024 * 1024
_TEXT_EXTS = frozenset(
    {".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm", ".xml", ".svg", ".yaml", ".yml"}
)


def _safe_relpath(base: Path, rel: str, *, for_write: bool = False) -> Path:
    clean = rel.strip().replace("\\", "/")
    parts = Path(clean).parts
    if not clean or not parts or clean.startswith("/") or ".." in parts:
        raise ValueError("워크스페이스 바깥 경로에는 접근할 수 없습니다.")
    # Walk every component BEFORE resolve() to block symlink escapes (A4).
    cur = base
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError("심볼릭 링크 경로에는 접근할 수 없습니다.")
    if for_write:
        first_low = parts[0].lower()
        second_low = parts[1].lower() if len(parts) >= 2 else ""
        if (
            first_low in {".pooka-chat", "context", "downloads"}
            or first_low.startswith(".")
            or (first_low == "files" and second_low in {"artifacts", "backups"})
        ):
            raise ValueError("POOKA 관리 영역이나 downloads 폴더에는 직접 쓸 수 없습니다.")
    target = cur.resolve()
    root = base.resolve()
    if target != root and root not in target.parents:
        raise ValueError("워크스페이스 바깥 경로에는 접근할 수 없습니다.")
    return target


def _backup_existing_file(workspace_root: Path, target: Path) -> Path:
    """Backup an existing file into `files/backups/` before replacing it (F11)."""
    if (workspace_root / "files").is_symlink() or (
        workspace_root / "files" / "backups"
    ).is_symlink():
        raise ValueError("백업 폴더가 심볼릭 링크라 파일을 바꿀 수 없습니다.")
    backups = workspace_root / "files" / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    dest = unique_backup_path(backups, f"{target.stem}-{ts}", target.suffix)
    shutil.copy2(target, dest)
    return dest


def build_builtin_tools(
    *,
    workspace_dir: Path | None,
    enabled_skills: list[SkillInfo],
    room: UUID | None = None,
) -> list[ToolDefinition]:
    """Assemble built-in local gateway tools available for a chat turn."""
    tools: list[ToolDefinition] = []

    if enabled_skills:

        async def _load_skill(args: dict[str, Any]) -> str:
            skill_id = str(args.get("skill_id") or "").strip()
            parsed = load_skill_body(skill_id, enabled_skills)
            if parsed is None:
                return f"스킬을 찾을 수 없거나 비활성 상태입니다: {skill_id}"
            return f"# Skill: {parsed.name}\n\n{parsed.body}"

        tools.append(
            ToolDefinition(
                name="load_skill",
                description="Load the full instructions of an enabled POOKA skill by id.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "skill_id": {
                            "type": "string",
                            "description": "Skill identifier from the available POOKA skills list.",
                        }
                    },
                    "required": ["skill_id"],
                    "additionalProperties": False,
                },
                kind="local_read",
                connector_id="pooka-skills",
                connector_name="POOKA 스킬",
                handler=_load_skill,
            )
        )

    if workspace_dir is not None:

        async def _workspace_list(args: dict[str, Any]) -> str:
            sub = str(args.get("folder") or "").strip()
            target = _safe_relpath(workspace_dir, sub) if sub else workspace_dir
            if not target.is_dir():
                return json.dumps({"files": []}, ensure_ascii=False)
            entries: list[dict[str, Any]] = []
            for item in sorted(target.iterdir(), key=lambda p: p.name):
                if item.name.startswith(".") or item.is_symlink():
                    continue
                stat = item.stat()
                entries.append(
                    {
                        "name": item.name,
                        "kind": "dir" if item.is_dir() else "file",
                        "size": stat.st_size if item.is_file() else 0,
                    }
                )
            return json.dumps({"files": entries[:200]}, ensure_ascii=False)

        async def _workspace_read(args: dict[str, Any]) -> str:
            rel = str(args.get("path") or "").strip()
            target = _safe_relpath(workspace_dir, rel)
            if not target.is_file() or target.is_symlink():
                raise ValueError(f"파일을 찾을 수 없습니다: {rel}")
            if target.suffix.lower() not in _TEXT_EXTS:
                raise ValueError(
                    f"텍스트로 바로 읽을 수 없는 형식입니다({target.suffix}). 전용 도구를 사용하세요."
                )
            data = target.read_bytes()
            if len(data) > _MAX_READ_BYTES:
                return data[:_MAX_READ_BYTES].decode("utf-8", errors="replace") + "\n…(생략됨)"
            return data.decode("utf-8", errors="replace")

        async def _workspace_write(args: dict[str, Any]) -> str:
            # File and marker writes wait on the shared-folder lock; keep them off the event loop.
            return await asyncio.to_thread(_workspace_write_sync, args)

        def _workspace_write_sync(args: dict[str, Any]) -> str:
            rel = str(args.get("path") or "").strip()
            content = args.get("content")
            if not isinstance(content, str):
                raise ValueError("저장할 텍스트 내용이 필요합니다.")
            encoded = content.encode("utf-8")
            if len(encoded) > _MAX_WRITE_BYTES:
                raise ValueError("파일 크기가 저장 한도(4 MB)를 넘습니다.")
            target = _safe_relpath(workspace_dir, rel, for_write=True)
            safe_workspace_name(target.name)
            replaced = False
            backup_rel = None
            # Back up and replace as one step so two writers cannot share a backup name.
            with folder_lock(workspace_dir):
                if target.exists():
                    if target.is_dir() or target.is_symlink():
                        raise ValueError("폴더나 심볼릭 링크는 덮어쓸 수 없습니다.")
                    backup = _backup_existing_file(workspace_dir, target)
                    backup_rel = str(backup.relative_to(workspace_dir))
                    record_backup_origin(
                        workspace_dir,
                        backup,
                        target.relative_to(workspace_dir.resolve()).as_posix(),
                    )
                    replaced = True
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    target.write_bytes(encoded)
                except PermissionError:
                    raise ValueError(
                        "파일이 다른 프로그램에서 열려 있어 바꿀 수 없습니다"
                    ) from None
            rel_written = target.relative_to(workspace_dir.resolve())
            if room is not None and rel_written.parts and rel_written.parts[0] == "files":
                sub_rel = "/".join(rel_written.parts[1:])
                if sub_rel:
                    record_chat_owned_file(workspace_dir, room, sub_rel)
            return json.dumps(
                {
                    "path": str(rel_written),
                    "bytes": len(encoded),
                    "replaced": replaced,
                    "backup": backup_rel,
                },
                ensure_ascii=False,
            )

        tools.extend(
            [
                ToolDefinition(
                    name="workspace_list",
                    description="List files and folders inside the active chat workspace.",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "folder": {
                                "type": "string",
                                "description": "Optional relative subfolder such as 'files' or 'downloads'.",
                            }
                        },
                        "additionalProperties": False,
                    },
                    kind="local_read",
                    connector_id="pooka-workspace",
                    connector_name="워크스페이스",
                    handler=_workspace_list,
                ),
                ToolDefinition(
                    name="workspace_read",
                    description="Read a UTF-8 text, markdown, CSV, HTML or JSON file in the chat workspace.",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Relative path inside the chat workspace.",
                            }
                        },
                        "required": ["path"],
                        "additionalProperties": False,
                    },
                    kind="local_read",
                    connector_id="pooka-workspace",
                    connector_name="워크스페이스",
                    handler=_workspace_read,
                ),
                ToolDefinition(
                    name="workspace_write",
                    description="Create or replace a file in the chat workspace (backs up replaced files to files/backups/).",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Relative destination path inside the chat workspace.",
                            },
                            "content": {
                                "type": "string",
                                "description": "UTF-8 file content to write.",
                            },
                        },
                        "required": ["path", "content"],
                        "additionalProperties": False,
                    },
                    kind="local_write",
                    connector_id="pooka-workspace",
                    connector_name="워크스페이스",
                    handler=_workspace_write,
                ),
            ]
        )

    # Report runtime availability flags consistently for OfficeCLI / kordoc tools
    if (
        settings.OFFICE_TOOLS_ENABLED
        and resolve_binary(settings.OFFICECLI_BIN) is not None
        and workspace_dir is not None
    ):

        async def _office_files(_args: dict[str, Any]) -> str:
            files_dir = workspace_dir / "files"
            if not files_dir.is_dir():
                return json.dumps({"files": []}, ensure_ascii=False)
            office_exts = {".docx", ".xlsx", ".pptx", ".pdf"}
            items = [
                p.name
                for p in sorted(files_dir.iterdir(), key=lambda p: p.name)
                if p.is_file() and p.suffix.lower() in office_exts
            ]
            return json.dumps({"files": items}, ensure_ascii=False)

        tools.append(
            ToolDefinition(
                name="office_files",
                description="List Office documents (.docx, .xlsx, .pptx, .pdf) in the chat workspace.",
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                kind="local_read",
                connector_id="officecli",
                connector_name="OfficeCLI",
                handler=_office_files,
            )
        )

    if settings.KORDOC_ENABLED and kordoc_status()[0] and workspace_dir is not None:

        async def _kordoc_extract(args: dict[str, Any]) -> str:
            from app.services.kordoc import extract_hancom_text

            rel = str(args.get("path") or "").strip()
            target = _safe_relpath(workspace_dir, rel)
            suffix = target.suffix.lower().lstrip(".")
            if not target.is_file() or suffix not in {"hwp", "hwpx"}:
                raise ValueError("HWP 또는 HWPX 파일만 읽을 수 있습니다.")
            if target.stat().st_size > _MAX_KORDOC_BYTES:
                raise ValueError("문서 크기가 한도(50 MB)를 넘어 읽을 수 없습니다.")
            extracted = await extract_hancom_text(target.read_bytes(), suffix)
            return extracted or ""

        tools.append(
            ToolDefinition(
                name="kordoc_extract",
                description="Extract Markdown text from a local HWP or HWPX document in the workspace.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Relative path to the .hwp or .hwpx file.",
                        }
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                kind="local_read",
                connector_id="kordoc",
                connector_name="kordoc",
                handler=_kordoc_extract,
            )
        )

    return tools
