from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, DBSession
from app.db.models.monitor import MonitorRule, MonitorRun
from app.schemas.monitor import MonitorEdit, MonitorInput, MonitorView, RunView
from app.services.monitoring import service
from app.services.monitoring.definition import YamlInput, preview
from app.services.monitoring.search import PublicResult, SearchHandoff, SearchRequest, public_search
from app.services.protected_runtime import room_dictionary

router = APIRouter(prefix="/conversations/{room}/monitors", tags=["monitoring"])


@router.get("", response_model=list[MonitorView])
async def list_rules(room: UUID, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return list(
        await db.scalars(
            select(MonitorRule)
            .where(MonitorRule.conversation_id == room)
            .order_by(MonitorRule.name)
        )
    )


@router.post("", response_model=MonitorView, status_code=201)
async def create_rule(room: UUID, body: MonitorInput, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return await service.create(db, room, body)


@router.post("/search", response_model=list[PublicResult] | SearchHandoff)
async def search(room: UUID, body: SearchRequest, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    terms, aliases = await room_dictionary(db, room)
    return await public_search(body, terms, aliases)


@router.post("/preview", response_model=MonitorInput)
async def preview_definition(room: UUID, body: YamlInput, db: DBSession, user: CurrentUser) -> Any:
    await service.check_room(db, room, user.id)
    return preview(body.content)


@router.patch("/{rule_id}", response_model=MonitorView)
async def edit_rule(
    room: UUID, rule_id: UUID, body: MonitorEdit, db: DBSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.edit(db, await service.get_rule(db, room, rule_id), body)


@router.delete("/{rule_id}", status_code=204)
async def delete_rule(room: UUID, rule_id: UUID, db: DBSession, user: CurrentUser) -> Response:
    await service.check_room(db, room, user.id)
    await db.delete(await service.get_rule(db, room, rule_id))
    return Response(status_code=204)


@router.get("/{rule_id}/history", response_model=list[RunView])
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


@router.post("/{rule_id}/{action}", response_model=MonitorView)
async def action(
    room: UUID, rule_id: UUID, action: service.Action, db: DBSession, user: CurrentUser
) -> Any:
    await service.check_room(db, room, user.id)
    return await service.act(db, await service.get_rule(db, room, rule_id), action)
