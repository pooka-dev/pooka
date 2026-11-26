"""Translate the standalone workbook stage into product document errors."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from zipfile import ZipFile

from app.core.exceptions import BadRequestError
from pipeline import workbook
from pipeline.contracts import SCHEMA_VERSION, Scalar, Target
from pipeline.contracts.workbook import WorkbookError, WorkbookStage
from pipeline.workbook import FIELD_LABELS as FIELD_LABELS
from pipeline.workbook import MAIN as MAIN
from pipeline.workbook import digest as digest


@contextmanager
def _document_errors() -> Generator[None]:
    try:
        yield
    except WorkbookError as exc:
        raise BadRequestError(message=str(exc), code="INVALID_DOCUMENT") from exc


class WorkbookAdapter:
    """Keep product HTTP errors stable with a replaceable, versioned workbook provider."""

    def __init__(self, stage: WorkbookStage) -> None:
        version = stage.schema_version
        if type(version) is not int or version != SCHEMA_VERSION:
            raise ValueError("Unsupported workbook stage version.")
        self._stage = stage

    def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
        with _document_errors():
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
            # Approval references belong to the app and are fresh for each inspection.
            return expected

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


def cell_labels(data: bytes, addresses: list[tuple[str, str]]) -> dict[tuple[str, str], str | None]:
    with _document_errors():
        return workbook.cell_labels(data, addresses)


def inspect_headers(
    data: bytes, selections: list[Target]
) -> dict[tuple[str, str], dict[int, tuple[str, str]]]:
    with _document_errors():
        return workbook.inspect_headers(data, selections)


def inspect_target(data: bytes, sheet: str, address: str) -> Target:
    return inspect_targets(data, [(sheet, address)])[0]


def patch(data: bytes, target: Target, value: Scalar) -> bytes:
    return patch_many(data, [(target, value)])
