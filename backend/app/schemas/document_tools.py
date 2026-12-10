"""Read-only status of the bundled document runtimes (OfficeCLI, kordoc, Archify)."""

from typing import Literal

from pydantic import BaseModel

DocumentToolId = Literal["officecli", "kordoc", "archify"]
DocumentToolState = Literal["ready", "disabled", "missing"]


class DocumentToolRead(BaseModel):
    id: DocumentToolId
    label: str
    state: DocumentToolState
    enabled: bool
    installed: bool
    version: str | None = None
    setting: str
    install_target: str


class DocumentToolList(BaseModel):
    items: list[DocumentToolRead]
    total: int
