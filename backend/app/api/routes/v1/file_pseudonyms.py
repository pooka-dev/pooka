"""Make, verify and restore same-format pseudonym copies inside an owned room."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DBWriteSession
from app.schemas.file_pseudonyms import FileProtectionInput, FileProtectionResult
from app.services.pii.file_pseudonyms import FilePseudonymService

router = APIRouter(prefix="/conversations/{room}/file-pseudonyms", tags=["file-pseudonyms"])


@router.post("", response_model=FileProtectionResult)
async def transform_file(
    room: UUID, body: FileProtectionInput, response: Response, db: DBWriteSession, user: CurrentUser
) -> Any:
    result = await FilePseudonymService(db, room, user.id).transform(body)
    response.headers["Cache-Control"] = "private, no-store"
    return result
