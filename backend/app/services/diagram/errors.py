"""Diagram domain exceptions."""

from app.core.exceptions import BadRequestError, ExternalServiceError


class DiagramSpecError(BadRequestError):
    """A diagram spec or name was refused before rendering."""

    code = "DIAGRAM_SPEC_REFUSED"


class DiagramUnavailableError(ExternalServiceError):
    """Node.js or the Archify package is missing, or the renderer could not start."""

    code = "DIAGRAM_UNAVAILABLE"
