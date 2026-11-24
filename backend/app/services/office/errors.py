"""Office domain exceptions."""

from app.core.exceptions import BadRequestError, ExternalServiceError


class OfficeArgumentError(BadRequestError):
    """An officecli invocation was refused before it ran (unsafe or unsupported)."""

    code = "OFFICE_ARGUMENT_REFUSED"


class OfficeUnavailableError(ExternalServiceError):
    """The officecli binary is missing or could not be started."""

    code = "OFFICE_UNAVAILABLE"
