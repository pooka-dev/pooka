from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, DBSession, DBWriteSession
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.models.conversation import Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.schemas.file import FileUploadResponse
from app.schemas.monitor import (
    ChecklistUpdate,
    LegacyMonitorInput,
    MissedSchedule,
    MissedScheduleBatch,
    MissedScheduleBatchResult,
    MonitorEdit,
    MonitorInput,
    MonitorView,
    NoticeConversion,
    NoticeRecheck,
    NoticeRegistration,
    NoticeRegistryEdit,
    NoticeRegistryEventRead,
    RunView,
    ScheduleDetection,
    ScheduleDraftContextInput,
    ScheduleDraftContextRead,
    ScheduleIntentInput,
    ScheduleIntentRead,
    SchedulePost,
    ScheduleProposalRead,
    ScheduleSource,
)
from app.services.analytics import track
from app.services.documents import DocumentService
from app.services.file_storage import MAX_UPLOAD_SIZE
from app.services.monitoring import (
    consent,
    notice_registry,
    notice_review,
    prompt_draft,
    proposals,
    service,
)
from app.services.monitoring.attention import AttentionItem, pending_attention
from app.services.monitoring.definition import YamlInput, detect_intent, preview, preview_intent
from app.services.monitoring.search import PublicResult, SearchHandoff, SearchRequest, public_search
from app.services.monitoring.tasks import attach_source, set_checklist_item, sources
from app.services.protected_runtime import room_dictionary

router = APIRouter(tags=["monitoring"])
room_router = APIRouter(prefix="/conversations/{room}/monitors")


@router.get("/attention", response_model=list[AttentionItem])
async def attention(db: DBSession, user: CurrentUser) -> Any:
    return await pending_attention(db, user.id)


@router.get("/schedules/missed", response_model=list[MissedSchedule])
async def missed_schedules(db: DBWriteSession, user: CurrentUser) -> Any:
    return await service.missed_schedules(db, user.id)


@router.post("/schedules/missed/run", response_model=MissedScheduleBatchResult)
async def run_missed_schedules(
    body: MissedScheduleBatch, db: DBWriteSession, user: CurrentUser
) -> Any:
    return await service.queue_missed_batch(db, user.id, body)


@room_router.get("", response_model=list[MonitorView])
async def list_rules(room: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return list(
        await db.scalars(
            select(MonitorRule)
            .where(MonitorRule.conversation_id == room)
            .order_by(MonitorRule.name)
        )
    )


def _schedule_kind(view: Any) -> str:
    task = view.get("task") if isinstance(view, dict) else getattr(view, "task", None)
    kind = task.get("kind") if isinstance(task, dict) else getattr(task, "kind", None)
    return (
        kind
        if kind in {"web", "reminder", "checklist", "review", "summary", "modify", "prompt"}
        else "other"
    )


@room_router.post("", response_model=MonitorView, status_code=201)
async def create_rule(
    room: UUID, body: LegacyMonitorInput, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    created = await service.create(db, room, body)
    track("schedule_created", kind=_schedule_kind(created))
    return created


@room_router.post("/search", response_model=list[PublicResult] | SearchHandoff)
async def search(room: UUID, body: SearchRequest, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    terms, aliases = await room_dictionary(db, room)
    return await public_search(body, terms, aliases)


@room_router.post("/preview", response_model=MonitorInput)
async def preview_definition(room: UUID, body: YamlInput, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return preview(body.content, default_browser=await service.default_browser(db, room))


@room_router.post("/schedule-intent", response_model=ScheduleIntentRead | None)
async def preview_schedule_intent(
    room: UUID, body: ScheduleIntentInput, db: DBSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return preview_intent(body)


@room_router.post("/schedule-detection", response_model=ScheduleDetection)
async def detect_schedule(
    room: UUID, body: ScheduleIntentInput, db: DBSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return detect_intent(body)


@room_router.post("/schedule-draft-context", response_model=ScheduleDraftContextRead)
async def schedule_draft_context(
    room: UUID, body: ScheduleDraftContextInput, db: DBSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await prompt_draft.build_draft_context(db, room, user.id, body)


@room_router.get("/external-destinations", response_model=dict[str, str])
async def external_destinations(room: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return {
        engine: target
        for engine in ("managed", "claude-managed", "company", "claude", "codex", "agy")
        if (target := consent.destination(engine))
    }


@room_router.get("/posts", response_model=list[SchedulePost])
async def schedule_posts(room: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    recent = await db.scalars(
        select(Message)
        .where(
            Message.conversation_id == room,
            Message.role == "assistant",
            Message.model_name.in_(("local-schedule", "local-monitor")),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(30)
    )
    return list(reversed(recent.all()))


@room_router.get("/task-sources", response_model=list[ScheduleSource])
async def task_sources(room: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return await sources(db, room)


@room_router.post("/task-sources", response_model=FileUploadResponse, status_code=201)
async def attach_task_source(
    room: UUID, file: UploadFile, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await attach_source(
        db,
        room,
        user.id,
        file.filename or "",
        file.content_type,
        await file.read(MAX_UPLOAD_SIZE + 1),
    )


@room_router.post("/proposals", response_model=ScheduleProposalRead, status_code=201)
async def create_proposal(
    room: UUID, body: MonitorInput, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await proposals.propose(db, room, user.id, body)


@room_router.post("/proposals/{proposal_id}/confirm", response_model=MonitorView)
async def confirm_proposal(
    room: UUID, proposal_id: UUID, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    confirmed = await proposals.confirm(db, room, user.id, proposal_id)
    track("schedule_created", kind=_schedule_kind(confirmed))
    return confirmed


@room_router.delete("/proposals/{proposal_id}", status_code=204)
async def cancel_proposal(
    room: UUID, proposal_id: UUID, db: DBWriteSession, user: CurrentUser
) -> Response:
    await service.check_room(db, room, user.id)
    await proposals.cancel(db, room, user.id, proposal_id)
    return Response(status_code=204)


@room_router.post("/{rule_id}/runs/{run_id}/notice-review", response_model=RunView)
async def recheck_notice(
    room: UUID,
    rule_id: UUID,
    run_id: UUID,
    body: NoticeRecheck,
    db: DBWriteSession,
    user: CurrentUser,
) -> Any:
    await service.check_room(db, room, user.id)
    return await notice_review.recheck(DocumentService(db, room, user.id), rule_id, run_id, body)


@room_router.post("/{rule_id}/notices", response_model=MonitorView)
async def register_notices(
    room: UUID, rule_id: UUID, body: NoticeRegistration, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.register_notices(
        db, await service.get_rule(db, room, rule_id), body.source_ids
    )


@room_router.get("/{rule_id}/notices/history", response_model=list[NoticeRegistryEventRead])
async def notice_history(room: UUID, rule_id: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return await notice_registry.history(db, await service.get_rule(db, room, rule_id))


@room_router.patch("/{rule_id}/notices", response_model=MonitorView)
async def amend_notices(
    room: UUID, rule_id: UUID, body: NoticeRegistryEdit, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.register_notices(
        db,
        await service.get_rule(db, room, rule_id),
        body.register_ids,
        remove_ids=body.remove_ids,
        detach_ids=body.detach_ids,
    )


@room_router.post("/{rule_id}/convert-notice", response_model=MonitorView)
async def convert_notice(
    room: UUID, rule_id: UUID, body: NoticeConversion, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.convert_notice(
        db,
        await service.get_rule(db, room, rule_id),
        body.notice_scope,
        confirm_target_change=body.confirm_target_change,
    )


@room_router.patch("/{rule_id}", response_model=MonitorView)
async def edit_rule(
    room: UUID, rule_id: UUID, body: MonitorEdit, db: DBWriteSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.edit(db, await service.get_rule(db, room, rule_id), body)


@room_router.delete("/{rule_id}", status_code=204)
async def delete_rule(room: UUID, rule_id: UUID, db: DBWriteSession, user: CurrentUser) -> Response:
    await service.check_room(db, room, user.id)
    await service.delete_rule(db, await service.get_rule(db, room, rule_id))
    return Response(status_code=204)


@room_router.patch("/{rule_id}/runs/{run_id}/checklist/{index}", status_code=204)
async def update_checklist_item(
    room: UUID,
    rule_id: UUID,
    run_id: UUID,
    index: Annotated[int, Path(ge=0, le=19)],
    body: ChecklistUpdate,
    db: DBWriteSession,
    user: CurrentUser,
) -> Response:
    await set_checklist_item(db, room, user.id, rule_id, run_id, index, body.checked)
    return Response(status_code=204)


@room_router.get("/runs/{run_id}/screenshot")
async def get_run_screenshot(room: UUID, run_id: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    full_path = await service.get_run_screenshot_path(db, room, run_id)
    return FileResponse(
        full_path,
        media_type="image/png",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@room_router.delete("/runs/{run_id}/screenshot", status_code=204, response_model=None)
async def delete_run_screenshot(
    room: UUID, run_id: UUID, db: DBWriteSession, user: CurrentUser
) -> Response:
    await service.check_room(db, room, user.id)
    await service.delete_run_screenshot(db, room, run_id)
    return Response(status_code=204)


@room_router.get("/runs/{run_id}", response_model=RunView)
async def read_occurrence(room: UUID, run_id: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    run = await db.scalar(
        select(MonitorRun)
        .join(MonitorRule)
        .where(MonitorRun.id == run_id, MonitorRule.conversation_id == room)
    )
    if run is None:
        raise NotFoundError("이 방의 예약 회차를 찾을 수 없습니다.")
    return run


@room_router.get("/{rule_id}/history", response_model=list[RunView])
async def history(room: UUID, rule_id: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    await service.get_rule(db, room, rule_id)
    return list(
        await db.scalars(
            select(MonitorRun)
            .where(MonitorRun.rule_id == rule_id)
            .order_by(MonitorRun.created_at.desc())
            .limit(100)
        )
    )


class BlockedRunConsent(BaseModel):
    destination: str = Field(min_length=1, max_length=2048)
    engine: str = Field(min_length=1, max_length=64)
    timezone: str = Field(min_length=1, max_length=128)


@room_router.post("/{rule_id}/runs/{run_id}/consent", response_model=MonitorView)
async def grant_run_consent(
    room: UUID,
    rule_id: UUID,
    run_id: UUID,
    body: BlockedRunConsent,
    db: DBWriteSession,
    user: CurrentUser,
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.grant_blocked_run_consent(
        db,
        await service.get_rule(db, room, rule_id),
        run_id,
        body.destination,
        body.engine,
        body.timezone,
    )


@room_router.post("/{rule_id}/{action}", response_model=MonitorView)
async def action(
    room: UUID,
    rule_id: UUID,
    action: service.Action,
    db: DBWriteSession,
    user: CurrentUser,
    expected_run: UUID | None = None,
) -> Any:
    await service.check_room(db, room, user.id)
    if action in {"cancel", "resume"} and expected_run is None:
        raise BadRequestError("실행할 조치와 연결된 회차를 선택하세요.")
    return await service.act(
        db, await service.get_rule(db, room, rule_id), action, expected_run=expected_run
    )


router.include_router(room_router)
