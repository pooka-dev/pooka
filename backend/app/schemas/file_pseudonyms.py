"""Contracts for local file pseudonymization, verification and restoration."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr


class FileProtectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["mask", "verify", "restore"]
    format: Literal["md", "txt", "csv", "xlsx", "docx", "hwpx"]
    data: SecretStr


class FileProtectionResult(BaseModel):
    operation: Literal["mask", "verify", "restore"]
    filename: str
    sha256: str
    changed: int
    unresolved: int
    removed_parts: tuple[str, ...] = ()
    data: str | None = None
