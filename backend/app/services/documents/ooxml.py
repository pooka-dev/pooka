"""Translate the standalone workbook stage into product document errors."""

from collections.abc import Generator
from contextlib import contextmanager
from string import hexdigits
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

from pydantic import ValidationError as ModelValidationError

from app.core.exceptions import BadRequestError
from pipeline import workbook
from pipeline.contracts import SCHEMA_VERSION, Scalar, Target
from pipeline.contracts.workbook import WorkbookError, WorkbookReader, WorkbookStage
from pipeline.workbook import FIELD_LABELS as FIELD_LABELS
from pipeline.workbook import MAIN as MAIN
from pipeline.workbook import digest as digest
from pipeline.workbook import same_value as same_value


@contextmanager
def _document_errors() -> Generator[None]:
    try:
        yield
    except WorkbookError as exc:
        raise BadRequestError(message=str(exc), code="INVALID_DOCUMENT") from exc


class WorkbookAdapter:
    """Keep product HTTP errors stable with a replaceable, versioned workbook provider."""

    def __init__(self, stage: WorkbookStage, *, reader: WorkbookReader | None = None) -> None:
        for provider in (stage, reader):
            if provider is not None:
                version = provider.schema_version
                if type(version) is not int or version != SCHEMA_VERSION:
                    raise ValueError("Unsupported workbook stage version.")
        self._stage = stage
        self._reader = reader

    def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
        with _document_errors():
            if self._reader is not None:
                workbook.validate_selection_structure(data, addresses, editable=True)
                reported = self._reader.inspect_targets(data, addresses.copy())
                return self._accept_targets(addresses, reported)
            # Preserve the original combined port's behavior for its consumers.
            expected = workbook.inspect_targets(data, addresses)
            if self._stage is not workbook:
                reported = self._stage.inspect_targets(data, addresses.copy())
                if not isinstance(reported, list) or len(reported) != len(expected):
                    raise WorkbookError("The workbook provider returned different targets.")
                for source, candidate in zip(expected, reported, strict=True):
                    if not isinstance(candidate, Target):
                        raise WorkbookError("The workbook provider returned an invalid target.")
                    basis = source.model_dump(exclude={"target_ref"})
                    proposed = candidate.model_dump(exclude={"target_ref"})
                    if proposed.keys() != basis.keys() or any(
                        type(proposed[key]) is not type(value) or proposed[key] != value
                        for key, value in basis.items()
                    ):
                        raise WorkbookError("The workbook provider returned different targets.")
            return expected

    @staticmethod
    def _accept_targets(addresses: list[tuple[str, str]], reported: list[Target]) -> list[Target]:
        if not isinstance(reported, list) or len(reported) != len(addresses):
            raise WorkbookError("The workbook reader returned different targets.")
        accepted = []
        for address, candidate in zip(addresses, reported, strict=True):
            if not isinstance(candidate, Target) or (candidate.sheet, candidate.cell) != address:
                raise WorkbookError("The workbook reader returned different targets.")
            if (
                candidate.has_formula
                or candidate.row_key is not None
                or candidate.row_key_issue is not None
            ):
                raise WorkbookError("The workbook reader returned app-managed target fields.")
            # Revalidate even preconstructed models. The app owns approval references.
            try:
                target = Target.model_validate(
                    {**candidate.model_dump(), "target_ref": uuid4().hex}
                )
            except ModelValidationError as exc:
                raise WorkbookError("The workbook reader returned an invalid target.") from exc
            if target.field_hint is not None and target.field_hint not in FIELD_LABELS:
                raise WorkbookError("The workbook reader returned an invalid field hint.")
            accepted.append(target)
        return accepted

    def cell_labels(
        self, data: bytes, addresses: list[tuple[str, str]]
    ) -> dict[tuple[str, str], str | None]:
        with _document_errors():
            if self._reader is None:
                return workbook.cell_labels(data, addresses)
            workbook.validate_selection_structure(data, addresses, editable=False)
            result = self._reader.cell_labels(data, addresses.copy())
            if (
                not isinstance(result, dict)
                or set(result) != set(addresses)
                or any(
                    value is not None and not isinstance(value, str) for value in result.values()
                )
            ):
                raise WorkbookError("The workbook reader returned invalid row labels.")
            return result

    def inspect_headers(
        self, data: bytes, selections: list[Target]
    ) -> dict[tuple[str, str], dict[int, tuple[str, str]]]:
        with _document_errors():
            if self._reader is None:
                return workbook.inspect_headers(data, selections)
            addresses = [(target.sheet, target.cell) for target in selections]
            workbook.validate_selection_structure(data, addresses, editable=True)
            keys = {(sheet, cell.rstrip("0123456789")) for sheet, cell in addresses}
            result = self._reader.inspect_headers(
                data, [target.model_copy() for target in selections]
            )
            if not isinstance(result, dict) or not set(result) <= keys:
                raise WorkbookError("The workbook reader returned different header columns.")
            for rows in result.values():
                if not isinstance(rows, dict):
                    raise WorkbookError("The workbook reader returned invalid headers.")
                for row, header in rows.items():
                    if (
                        type(row) is not int
                        or not 1 <= row <= 3
                        or not isinstance(header, tuple)
                        or len(header) != 2
                        or not isinstance(header[0], str)
                        or not header[0].strip()
                        or len(header[0]) > 256
                        or not isinstance(header[1], str)
                        or len(header[1]) != 64
                        or any(char not in hexdigits for char in header[1])
                    ):
                        raise WorkbookError("The workbook reader returned invalid headers.")
            return result

    def patch_many(self, data: bytes, updates: list[tuple[Target, Scalar]]) -> bytes:
        with _document_errors():
            if self._stage is workbook:
                return workbook.patch_many(data, updates)
            supplied = [(target.model_copy(), value) for target, value in updates]
            candidate = self._stage.patch_many(data, supplied)
            if not isinstance(candidate, bytes):
                raise WorkbookError("The workbook provider did not return file bytes.")
            workbook.verify_copy(data, candidate, updates)
            return candidate


DEFAULT_WORKBOOK = WorkbookAdapter(workbook)
inspect_targets = DEFAULT_WORKBOOK.inspect_targets
patch_many = DEFAULT_WORKBOOK.patch_many


def read_cell_values(data: bytes, addresses: list[tuple[str, str]]) -> list[Scalar]:
    with _document_errors():
        return workbook.read_cell_values(data, addresses)


@contextmanager
def package(data: bytes) -> Generator[ZipFile]:
    with _document_errors(), workbook.package(data) as archive:
        yield archive


def xml(archive: ZipFile, name: str) -> Any:
    with _document_errors():
        return workbook.xml(archive, name)


def coordinate(address: str) -> tuple[int, int]:
    with _document_errors():
        return workbook.coordinate(address)


cell_labels = DEFAULT_WORKBOOK.cell_labels
inspect_headers = DEFAULT_WORKBOOK.inspect_headers


def inspect_target(data: bytes, sheet: str, address: str) -> Target:
    return inspect_targets(data, [(sheet, address)])[0]


def patch(data: bytes, target: Target, value: Scalar) -> bytes:
    return patch_many(data, [(target, value)])
