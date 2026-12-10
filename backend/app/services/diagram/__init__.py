"""Native diagrams via Archify (https://github.com/tt-a1i/archify, Apache-2.0).

Thick domain: the facade (`DiagramService`) is the public API; the Node
runner and the spec/reference helpers are package-internal.
"""

from app.services.diagram.errors import DiagramSpecError, DiagramUnavailableError
from app.services.diagram.facade import (
    SPEC_SUFFIX,
    DiagramRender,
    DiagramService,
    get_diagram_service,
)
from app.services.diagram.runner import archify_version, resolve_archify
from app.services.diagram.spec import DIAGRAM_TYPES, DiagramType

__all__ = [
    "DIAGRAM_TYPES",
    "SPEC_SUFFIX",
    "DiagramRender",
    "DiagramService",
    "DiagramSpecError",
    "DiagramType",
    "DiagramUnavailableError",
    "archify_version",
    "get_diagram_service",
    "resolve_archify",
]
