"""Preserve product errors at the independent evidence stage boundary."""

from uuid import UUID

from app.core.exceptions import BadRequestError
from pipeline.contracts import SourceIR
from pipeline.contracts.workbook import WorkbookError
from pipeline.sources import HP as HP
from pipeline.sources import SourceError, extract


def source_ir(
    file_id: UUID,
    kind: str,
    data: bytes,
    markdown: str | None,
    structured: bytes | None = None,
    *,
    id_column: str | None = None,
) -> SourceIR:
    try:
        return extract(file_id, kind, data, markdown, structured, id_column=id_column)
    except WorkbookError as exc:
        raise BadRequestError(message=str(exc), code="INVALID_DOCUMENT") from exc
    except SourceError as exc:
        raise BadRequestError(message=str(exc)) from exc
