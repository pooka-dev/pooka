"""Authenticated, owner-only document changes and local version history."""

from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.db.session import get_db_session
from app.schemas.documents import (
    ColumnRuleInput,
    ColumnRuleRead,
    Proposal,
    RedactionInput,
    RedactionResult,
    RunApprove,
    RunCreate,
    RunExecute,
    RunPreviewRead,
    RunRead,
    RunRestore,
    SourceIR,
)
from app.services.documents import DocumentService
from app.services.protected_runtime import until_disconnect

router = APIRouter(prefix="/conversations/{conversation_id}/documents", tags=["documents"])

# The workbench refetches document state as soon as a mutation succeeds.
DocumentSession = Annotated[AsyncSession, Depends(get_db_session, scope="function")]


async def owned_service(
    conversation_id: UUID, db: DocumentSession, user: CurrentUser
) -> DocumentService:
    service = DocumentService(db, conversation_id, user.id)
    await service.authorize()
    return service


Service = Annotated[DocumentService, Depends(owned_service)]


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


@router.post("/runs/{run_id}/approve", response_model=RunRead)
async def approve(run_id: UUID, body: RunApprove, service: Service) -> Any:
    return await service.approve(run_id, body)


@router.post("/runs/{run_id}/reject", response_model=RunRead)
async def reject(run_id: UUID, service: Service) -> Any:
    return await service.reject(run_id)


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


@router.delete("/runs/{run_id}/column-rules/{target_ref}", response_model=list[ColumnRuleRead])
async def forget_column_rule(run_id: UUID, target_ref: str, service: Service) -> Any:
    return await service.column_rules(run_id, target_ref)


@router.post("/image-redactions", response_model=RedactionResult, status_code=201)
async def image_redaction(body: RedactionInput, service: Service) -> Any:
    return await service.redact_image(body.image_id)
