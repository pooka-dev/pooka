"""The v1 port for inspecting and patching selected workbook cells."""

from typing import Protocol

from pipeline.contracts.documents import Scalar, Target


class WorkbookError(Exception):
    """The workbook, selected targets or proposed copy failed validation."""


class WorkbookPackageError(WorkbookError):
    """The store cannot safely open or parse the workbook package."""


class WorkbookStage(Protocol):
    """Inspect selections in order and apply changes by sheet and cell.

    The app issues its own target references. Providers use the selected cell and expected value
    when applying a change.
    """

    @property
    def schema_version(self) -> int: ...

    def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]: ...

    def patch_many(self, data: bytes, updates: list[tuple[Target, Scalar]]) -> bytes: ...
