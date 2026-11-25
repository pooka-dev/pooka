"""Reusable local page scopes for the signed-in desktop user."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DBSession
from app.core.exceptions import NotFoundError
from app.db.models.monitor import SavedPage
from app.schemas.monitor import MonitorInput, Name, Selector

router = APIRouter(prefix="/pages", tags=["monitoring"])


class PageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name
    url: str = Field(max_length=2048)
    selector: Selector = "main"
    position: int = Field(ge=0, le=100000, default=0)

    @field_validator("url")
    @classmethod
    def web_url(cls, value: str) -> str:
        return MonitorInput.web_url(value)


class PageRead(PageInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


async def owned(db: AsyncSession, page: UUID, user: UUID) -> SavedPage:
    item = await db.scalar(select(SavedPage).where(SavedPage.id == page, SavedPage.user_id == user))
    if not item:
        raise NotFoundError("저장한 페이지를 찾을 수 없습니다.")
    return item


@router.get("", response_model=list[PageRead])
async def saved(db: DBSession, user: CurrentUser) -> Any:
    return list(
        await db.scalars(
            select(SavedPage)
            .where(SavedPage.user_id == user.id)
            .order_by(SavedPage.position, SavedPage.name, SavedPage.id)
        )
    )


@router.post("", response_model=PageRead, status_code=201)
async def save(body: PageInput, db: DBSession, user: CurrentUser) -> Any:
    item = SavedPage(user_id=user.id, **body.model_dump())
    db.add(item)
    await db.flush()
    return item


@router.put("/{page}", response_model=PageRead)
async def edit(page: UUID, body: PageInput, db: DBSession, user: CurrentUser) -> Any:
    item = await owned(db, page, user.id)
    for name, value in body.model_dump().items():
        setattr(item, name, value)
    await db.flush()
    return item


@router.delete("/{page}", status_code=204)
async def remove(page: UUID, db: DBSession, user: CurrentUser) -> Response:
    await db.delete(await owned(db, page, user.id))
    return Response(status_code=204)
