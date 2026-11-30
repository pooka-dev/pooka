from __future__ import annotations

import asyncio
import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, UUID, uuid5

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.models.chat_file import ChatFile
from app.repositories import chat_file as files_repo
from app.repositories import document as repo
from app.repositories import file_pseudonym as vault_repo
from app.schemas.documents import (
    RunRead,
    SourceIR,
    WorkbookEdit,
    WorkbookEditValue,
    WorkbookEditView,
    WorkspaceWorkbookRead,
)
from app.services.file_storage import MAX_UPLOAD_SIZE
from app.services.office import get_office_service
from app.services.pii.file_keysets import load_vault
from app.services.protected_runtime.privacy import token_shaped
from pipeline.contracts.documents import ReviewedChange
from pipeline.file_pseudonyms import RESERVED, FileProtectionError, Vault, restore
from pipeline.workbook.ooxml import (
    MAIN,
    WorkbookError,
    WorkbookPackageError,
    coordinate,
    digest,
    package,
    value_of,
    worksheet,
    xml,
)

if TYPE_CHECKING:
    from app.services.documents.facade import DocumentService


def _read_workspace_workbook(path: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise NotFoundError(message="Workbook not found.")
            data = stream.read(MAX_UPLOAD_SIZE + 1)
    except OSError as exc:
        raise NotFoundError(message="Workbook not found.") from exc
    if len(data) > MAX_UPLOAD_SIZE:
        raise BadRequestError(message="The workspace workbook exceeds the document size limit.")
    return data


async def import_workspace(service: DocumentService, filename: str) -> WorkspaceWorkbookRead:
    if Path(filename).suffix.lower() != ".xlsx":
        raise BadRequestError(message="Choose an XLSX workbook.")
    office = get_office_service()
    path = office.resolve_file(office.existing_workspace(service.room), filename)
    data = await asyncio.to_thread(_read_workspace_workbook, path)
    key = uuid5(NAMESPACE_URL, f"pooka:workbook:{service.room}:{filename}:{digest(data)}")
    await repo.lock_owned_room(service.db, service.room, service.user)
    existing = await files_repo.get_by_id(service.db, key)
    if existing is None:
        await service.files.save_file(
            user_id=service.user,
            filename=filename,
            data=data,
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            file_type="xlsx",
            file_id=key,
        )
        await repo.open_head(service.db, service.room, key)
    elif existing.user_id != service.user:
        raise NotFoundError(message="Workbook not found.")
    return WorkspaceWorkbookRead(id=key)


def read_view(data: bytes) -> list[dict]:
    sheets = []
    count = 0
    with package(data) as archive:
        shared_strings = (
            xml(archive, "xl/sharedStrings.xml").findall(MAIN + "si")
            if ("xl/sharedStrings.xml" in archive.namelist())
            else []
        )
        for entry in xml(archive, "xl/workbook.xml").iter(MAIN + "sheet"):
            if entry.get("state", "visible") != "visible":
                continue
            name = entry.get("name")
            _, root = worksheet(archive, name)
            cells = []
            for cell in root.findall(f"{MAIN}sheetData/{MAIN}row/{MAIN}c"):
                address = cell.get("r", "")
                row, column = coordinate(address)
                if row > 5000 or column > 256:
                    continue
                count += 1
                if count > 20_000:
                    raise WorkbookError("The workbook is too large for the local editor.")
                value = value_of(archive, cell, shared_strings=shared_strings)
                editable = (
                    entry.get("state", "visible") == "visible"
                    and root.find(MAIN + "sheetProtection") is None
                    and cell.find(MAIN + "f") is None
                )
                cells.append(
                    {
                        "row": row,
                        "column": column,
                        "address": address,
                        "value": value,
                        "editable": editable,
                        "formula": cell.findtext(MAIN + "f"),
                    }
                )
            merges = [merge.get("ref") for merge in root.iter(MAIN + "mergeCell")]
            sheets.append({"name": name, "cells": cells, "merges": merges})
    if not sheets:
        raise WorkbookError("The workbook has no supported visible sheets.")
    return sheets


def _has_file_tokens(data: bytes) -> bool:
    with package(data) as archive:
        for filename in archive.namelist():
            if filename.lower().endswith((".xml", ".rels")):
                root = xml(archive, filename)
                if RESERVED.search("".join(root.itertext())):
                    return True
                if any(
                    RESERVED.search(value) for node in root.iter() for value in node.attrib.values()
                ):
                    return True
    return False


async def _restore(service: DocumentService, data: bytes) -> bytes:
    try:
        if not await asyncio.to_thread(_has_file_tokens, data):
            return data
    except WorkbookPackageError as exc:
        raise BadRequestError(message=str(exc), code="EDITOR_RESTORE_FAILED") from exc
    row = await vault_repo.read(service.db, service.room)
    vault = (
        load_vault(
            row.ciphertext, room=service.room, revision=row.revision, secret=settings.SECRET_KEY
        )
        if row
        else Vault()
    )
    try:
        output, report = await asyncio.to_thread(restore, data, ".xlsx", vault=vault)
    except FileProtectionError as exc:
        raise BadRequestError(message=str(exc), code="EDITOR_RESTORE_FAILED") from exc
    if report.unresolved:
        raise BadRequestError(
            message="This room could not restore every workbook value.",
            code="EDITOR_RESTORE_FAILED",
        )
    return output if report.changed else data


async def _open(
    service: DocumentService, workbook: UUID
) -> tuple[ChatFile, UUID, UUID | None, bytes, bytes]:
    book, original = await service.load_attached(workbook)
    if book.file_type != "xlsx":
        raise BadRequestError(message="Choose an XLSX workbook.")
    head = await service.db.get(repo.WorkbookHead, (service.room, workbook))
    current = head.current_file_id if head else workbook
    raw = original if current == workbook else (await service.load(current))[1]
    return book, current, head.edit_draft_id if head else None, raw, await _restore(service, raw)


async def view(service: DocumentService, workbook: UUID) -> WorkbookEditView:
    book, version, edit_id, _, data = await _open(service, workbook)
    try:
        sheets = await asyncio.to_thread(read_view, data)
    except (WorkbookError, WorkbookPackageError) as exc:
        raise BadRequestError(message=str(exc)) from exc
    edits = []
    if edit_id is not None:
        run = await repo.get(service.db, service.room, edit_id)
        if run.status == "DRAFT_READY":
            addresses = {
                unit["target_ref"]: (unit["sheet"], unit["cell"])
                for unit in run.workbook_ir["units"]
            }
            for change in run.changes:
                sheet, cell = addresses[change["target_ref"]]
                edits.append(WorkbookEditValue(sheet=sheet, cell=cell, value=change["value"]))
    return WorkbookEditView(
        filename=book.filename,
        version=version,
        edit_id=edit_id,
        sheets=sheets,
        edits=edits,
    )


async def save(service: DocumentService, workbook: UUID, request: WorkbookEdit) -> RunRead:
    from app.services.protected_runtime.preview import revoke_previews

    book, version, edit_id, raw, base = await _open(service, workbook)
    if version != request.base_version_id or edit_id != request.expected_edit_id:
        raise repo.conflict()
    if not request.changes and not request.proposal_run_id:
        raise BadRequestError(message="Edit at least one cell.")
    desired = {(item.sheet, item.cell): item.value for item in request.changes}
    if len(desired) != len(request.changes) or any(
        isinstance(value, str) and (token_shaped(value) or RESERVED.search(value))
        for value in desired.values()
    ):
        raise BadRequestError(message="Duplicate cells or unresolved token text.")

    existing: dict[tuple[str, str], ReviewedChange] = {}
    prior_id = request.proposal_run_id or edit_id
    if prior_id is not None:
        prior = await repo.get(service.db, service.room, prior_id)
        if prior.notice_run_id:
            raise BadRequestError("예약의 셀 변경은 원래 회차에서 수락하세요.")
        if prior.workbook_id != workbook or prior.base_version_id != version:
            raise repo.conflict()
        if prior.status != "DRAFT_READY":
            if request.proposal_run_id:
                raise repo.conflict()
            prior = None
    else:
        prior = None
    if prior is not None:
        await service._base(prior)
        for change in prior.changes:
            selected = next(
                unit
                for unit in prior.workbook_ir["units"]
                if unit["target_ref"] == change["target_ref"]
            )
            existing[selected["sheet"], selected["cell"]] = ReviewedChange.model_validate(change)
        evidence_ir, source_id, source_name = (
            prior.evidence_ir,
            prior.source_id,
            prior.source_filename,
        )
    else:
        _, original = await service.load(workbook)
        evidence_ir = SourceIR(
            source_id=workbook,
            source_version_id=workbook,
            source_kind="xlsx",
            fingerprint=digest(original),
            extraction_status="complete",
            units=[],
            diagnostics=[],
        ).model_dump(mode="json")
        source_id, source_name = workbook, book.filename

    addresses = list(dict.fromkeys([*existing, *desired]))
    if len(addresses) > 32:
        raise BadRequestError(message="A review can include up to 32 cells.")
    targets = await asyncio.to_thread(service.workbook.inspect_targets, base, addresses)
    changes = []
    for cell, target in zip(addresses, targets, strict=True):
        before = existing.get(cell)
        if cell not in desired and request.proposal_run_id is None:
            continue
        if cell not in desired or (
            before is not None
            and type(desired[cell]) is type(before.value)
            and desired[cell] == before.value
        ):
            if before is not None:
                changes.append(before.model_copy(update={"target_ref": target.target_ref}))
            continue
        after = desired[cell]
        if type(target.expected_value) is type(after) and target.expected_value == after:
            continue
        changes.append(
            ReviewedChange(
                op="set_cell_value",
                target_ref=target.target_ref,
                value=after,
                evidence_refs=[],
                origin="user",
            )
        )
    if not changes:
        raise BadRequestError(message="The workbook contains no value changes.")
    if await repo.open_head(service.db, service.room, workbook) != version:
        raise repo.conflict()
    fingerprint = digest(raw)
    workbook_ir = SourceIR(
        source_id=workbook,
        source_version_id=version,
        source_kind="xlsx",
        fingerprint=fingerprint,
        extraction_status="complete",
        units=targets,
        diagnostics=[],
    )
    run = await repo.create(
        service.db,
        conversation_id=service.room,
        workbook_id=workbook,
        base_version_id=version,
        source_id=source_id,
        source_filename=source_name,
        workbook_filename=book.filename,
        workbook_ir=workbook_ir.model_dump(mode="json"),
        evidence_ir=evidence_ir,
        base_sha256=fingerprint,
        status="READY",
    )
    run.edit_revision_id = run.id
    draft, sha = await service._draft(run, base, changes)
    await repo.transition(
        service.db,
        run,
        "DRAFT_READY",
        changes=[item.model_dump(mode="json") for item in changes],
        draft_file_id=draft,
        draft_sha256=sha,
    )
    await repo.set_edit_revision(
        service.db, service.room, workbook, version, request.expected_edit_id, run.id
    )
    revoke_previews(f"{service.user}:{service.room}:{workbook}:")
    return service.read(run, version)


async def discard(service: DocumentService, workbook: UUID, current: UUID, revision: UUID) -> None:
    from app.services.protected_runtime.preview import revoke_previews

    run = await repo.get(service.db, service.room, revision)
    if run.workbook_id != workbook or run.base_version_id != current or run.status != "DRAFT_READY":
        raise repo.conflict()
    await repo.set_edit_revision(service.db, service.room, workbook, current, revision, None)
    await repo.transition(service.db, run, "REJECTED")
    revoke_previews(f"{service.user}:{service.room}:{workbook}:")
