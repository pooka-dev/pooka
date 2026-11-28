from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser
from app.services.protected_runtime.session_view import configure_memory
from app.services.storage_budget import repair_policy, set_policy, usage

router = APIRouter(prefix="/storage", tags=["storage"])


class StorageLimit(BaseModel):
    limit_bytes: int | None = Field(default=None, gt=0, le=2**53 - 1, strict=True)
    memory_limit_bytes: int | None = Field(default=None, ge=1024**2, le=64 * 1024**2, strict=True)
    warning_percent: int | None = Field(default=None, ge=50, le=95, strict=True)
    sqlite_cache_kib: int | None = Field(default=None, ge=256, le=65536, strict=True)


@router.get("")
async def read_storage(user: CurrentUser) -> dict[str, int]:
    state = await run_in_threadpool(usage)
    return state | configure_memory(state)


@router.put("")
async def change_limit(body: StorageLimit, user: CurrentUser) -> dict[str, int]:
    state = await run_in_threadpool(set_policy, body.model_dump(exclude_none=True))
    return state | configure_memory(state)


@router.post("/repair")
async def repair_storage(user: CurrentUser) -> dict[str, int]:
    state = await run_in_threadpool(repair_policy)
    return state | configure_memory(state)
