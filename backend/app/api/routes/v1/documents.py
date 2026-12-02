"""Authenticated, owner-only document changes and local version history."""

from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.db.session import get_db_session
from app.schemas.documents import (
    CheckpointPreview,
    ColumnRuleInput,
    ColumnRuleRead,
    ColumnRuleRemovalInput,
    ColumnRuleRemovalRead,
    Proposal,
    RedactionInput,
    RedactionResult,
    RunApprove,
    RunCreate,
    RunExecute,
    RunPreviewRead,
    RunRead,
    RunRestore,
    RunTextReviewPending,
    RunTextReviewRequest,
    SourceIR,
    WorkbookEdit,
    WorkbookEditView,
    WorkspaceWorkbookImport,
    WorkspaceWorkbookRead,
)
from app.services.analytics import track
from app.services.documents import DocumentService, editor
from app.services.kordoc import render_hancom_page
from app.services.monitoring.notice_review import NoticeChanged
from app.services.protected_runtime import until_disconnect

router = APIRouter(prefix="/conversations/{conversation_id}/documents", tags=["documents"])
text_review_router = APIRouter(prefix=router.prefix, tags=["documents"])

# The workbench refetches document state as soon as a mutation succeeds.
DocumentSession = Annotated[AsyncSession, Depends(get_db_session, scope="function")]


async def owned_service(
    conversation_id: UUID, db: DocumentSession, user: CurrentUser
) -> DocumentService:
    service = DocumentService(db, conversation_id, user.id)
    await service.authorize()
    return service


Service = Annotated[DocumentService, Depends(owned_service)]


@router.post("/workspace-workbook", response_model=WorkspaceWorkbookRead)
async def import_workspace_workbook(body: WorkspaceWorkbookImport, service: Service) -> Any:
    return await editor.import_workspace(service, body.filename)


@router.get("/workbooks/{workbook_id}", response_model=WorkbookEditView)
async def view_workbook(workbook_id: UUID, service: Service, response: Response) -> Any:
    response.headers["Cache-Control"] = "no-store"
    return await editor.view(service, workbook_id)


@router.post("/workbooks/{workbook_id}/edits", response_model=RunRead, status_code=201)
async def save_workbook_edit(workbook_id: UUID, request: WorkbookEdit, service: Service) -> Any:
    return await editor.save(service, workbook_id, request)


@router.delete("/workbooks/{workbook_id}/edits/{edit_id}", status_code=204)
async def discard_workbook_edit(
    workbook_id: UUID, edit_id: UUID, base_version_id: UUID, service: Service
) -> Response:
    await editor.discard(service, workbook_id, base_version_id, edit_id)
    return Response(status_code=204)


@router.get("/runs/{run_id}/draft-file", response_model=None)
async def download_workbook_draft(run_id: UUID, service: Service) -> Response:
    filename, data = await service.draft_file(run_id)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe=""),
        },
    )


@router.get("/hancom/{file_id}/page/{page}", response_model=None)
async def hancom_page(
    file_id: UUID, page: Annotated[int, PathParam(ge=1, le=100)], service: Service
) -> Response:
    file, data = await service.load_attached(file_id)
    svg = await render_hancom_page(data, file.file_type, page)
    return Response(
        svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'; img-src data:; style-src 'none'",
        },
    )


@router.post("/runs", response_model=RunRead, status_code=status.HTTP_201_CREATED)
async def create_run(body: RunCreate, service: Service) -> Any:
    return await service.start(body)


@router.get("/runs", response_model=list[RunRead])
async def history(
    service: Service,
    limit: int = Query(50, ge=1, le=100),
    skip: int = Query(0, ge=0),
    current_only: bool = False,
) -> Any:
    return await service.history(limit, skip, current_only)


@router.get("/runs/{run_id}", response_model=RunRead)
async def read_run(run_id: UUID, service: Service) -> Any:
    return await service.get(run_id)


@router.get("/runs/{run_id}/approved-file", response_model=None)
async def approved_file(run_id: UUID, service: Service) -> Response:
    filename, content = await service.approved_file(run_id)
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe=""),
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/runs/{run_id}/propose", response_model=RunRead)
async def propose(run_id: UUID, body: Proposal, service: Service) -> Any:
    return await service.propose(run_id, body)


@router.post("/runs/{run_id}/correct", response_model=RunRead, status_code=201)
async def correct(run_id: UUID, body: Proposal, service: Service) -> Any:
    return await service.correct(run_id, body)


@router.post("/runs/{run_id}/execute", response_model=RunRead)
async def execute(run_id: UUID, body: RunExecute, service: Service, request: Request) -> Any:
    return await until_disconnect(request, service.execute(run_id, body))


@router.post("/runs/{run_id}/preview", response_model=RunPreviewRead)
async def preview(run_id: UUID, body: RunExecute, service: Service) -> Any:
    return await service.preview(run_id, body)


@text_review_router.post(
    "/runs/{run_id}/text-review", response_model=RunPreviewRead | RunTextReviewPending
)
async def preview_text_review(
    run_id: UUID, body: RunTextReviewRequest, service: Service, response: Response
) -> Any:
    if settings.DOCUMENT_TEXT_REVIEW_EXPERIMENT == "off":
        raise NotFoundError()
    response.headers["Cache-Control"] = "no-store"
    return await service.preview_text_review(run_id, body)


@router.post("/runs/{run_id}/approve", response_model=RunRead)
async def approve(run_id: UUID, body: RunApprove, service: Service) -> Any:
    try:
        approved = await service.approve(run_id, body)
        track("document_approved")
        return approved
    except NoticeChanged as exc:
        # A normal response lets the session commit the hold and invalidate the stale copy.
        return JSONResponse(
            status_code=409,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )


@router.post("/runs/{run_id}/reject", response_model=RunRead)
async def reject(run_id: UUID, service: Service) -> Any:
    return await service.reject(run_id)


@router.get("/runs/{run_id}/restore-preview", response_model=CheckpointPreview)
async def preview_restore(run_id: UUID, service: Service) -> Any:
    return await service.preview_restore(run_id)


@router.post("/runs/{run_id}/restore", response_model=RunRead)
async def restore(run_id: UUID, body: RunRestore, service: Service) -> Any:
    return await service.restore(run_id, body)


@router.get("/runs/{run_id}/sources", response_model=list[SourceIR])
async def read_sources(run_id: UUID, service: Service) -> Any:
    return await service.sources(run_id)


@router.get("/runs/{run_id}/column-rules", response_model=list[ColumnRuleRead])
async def column_rules(run_id: UUID, service: Service) -> Any:
    return await service.column_rules(run_id)


@router.put("/runs/{run_id}/column-rules/{target_ref}", response_model=list[ColumnRuleRead])
async def set_column_rule(
    run_id: UUID, target_ref: str, body: ColumnRuleInput, service: Service
) -> Any:
    return await service.column_rules(run_id, target_ref, body)


@router.delete("/runs/{run_id}/column-rules/{target_ref}", response_model=ColumnRuleRemovalRead)
async def forget_column_rule(
    run_id: UUID,
    target_ref: str,
    service: Service,
    body: ColumnRuleRemovalInput | None = None,
) -> Any:
    return await service.remove_column_rule(run_id, target_ref, body or ColumnRuleRemovalInput())


@router.post("/image-redactions", response_model=RedactionResult, status_code=201)
async def image_redaction(body: RedactionInput, service: Service) -> Any:
    return await service.redact_image(body.image_id)
