"""OOXML implementation of the v1 workbook port."""

from pipeline.workbook.ooxml import (
    FIELD_LABELS,
    MAIN,
    cell_labels,
    coordinate,
    digest,
    inspect_headers,
    inspect_targets,
    package,
    patch_many,
    read_cell_values,
    same_value,
    validate_selection_structure,
    verify_copy,
    worksheet,
    xml,
)

schema_version = 1

__all__ = [
    "FIELD_LABELS",
    "MAIN",
    "cell_labels",
    "coordinate",
    "digest",
    "inspect_headers",
    "inspect_targets",
    "package",
    "patch_many",
    "read_cell_values",
    "same_value",
    "schema_version",
    "validate_selection_structure",
    "verify_copy",
    "worksheet",
    "xml",
]
