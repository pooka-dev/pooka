"""Committed JSON Schema snapshots of the shared contracts, one file per published model.

The snapshots use Pydantic's validation-mode JSON Schema (draft 2020-12); nested models such as
``Evidence``, ``Target`` and ``CellChange`` appear under ``$defs``. After a deliberate contract
change, regenerate them from ``backend/`` with ``python -m pipeline.contracts.schema --write``;
``python -m pipeline.contracts.schema`` exits 1 and names the files that differ.
"""

import json
from pathlib import Path

from pydantic import BaseModel

from pipeline.contracts.documents import ModelProposal, Proposal, ReviewedChange, SourceIR
from pipeline.contracts.stages import ErrorResponse, RunCreated, StageRequest, StageResult

DIRECTORY = Path(__file__).resolve().parent
MODELS: dict[str, type[BaseModel]] = {
    "SourceIR": SourceIR,
    "ModelProposal": ModelProposal,
    "Proposal": Proposal,
    "ReviewedChange": ReviewedChange,
    "StageRequest": StageRequest,
    "RunCreated": RunCreated,
    "StageResult": StageResult,
    "ErrorResponse": ErrorResponse,
}


def render(model: type[BaseModel]) -> str:
    """The snapshot text of one model: sorted keys, two-space indent, final newline."""
    schema = model.model_json_schema(mode="validation")
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def expected() -> dict[str, str]:
    return {f"{name}.json": render(model) for name, model in MODELS.items()}


def drift(directory: Path | None = None) -> list[str]:
    """Snapshot file names that are missing, differ from the models or belong to no model."""
    directory = directory or DIRECTORY
    wanted = expected()
    present = {path.name for path in directory.glob("*.json")}
    changed = {
        name
        for name, text in wanted.items()
        if name not in present or (directory / name).read_text(encoding="utf-8") != text
    }
    return sorted(changed | (present - wanted.keys()))


def write(directory: Path | None = None) -> list[str]:
    """Bring the snapshots in line with the models and return the file names that changed."""
    directory = directory or DIRECTORY
    wanted = expected()
    stale = drift(directory)
    for name in stale:
        path = directory / name
        if name in wanted:
            path.write_text(wanted[name], encoding="utf-8", newline="\n")
        else:
            path.unlink()
    return stale
