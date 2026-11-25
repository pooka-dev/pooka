from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.services.storage_budget import set_limit, usage

router = APIRouter(prefix="/storage", tags=["storage"])


class StorageLimit(BaseModel):
    limit_bytes: int = Field(gt=0, le=2**53 - 1)


@router.get("")
def read_storage(user: CurrentUser) -> dict[str, int]:
    return usage()


@router.put("")
def change_limit(body: StorageLimit, user: CurrentUser) -> dict[str, int]:
    return set_limit(body.limit_bytes)
