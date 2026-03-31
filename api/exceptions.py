"""Custom exceptions for telemt REST API interactions."""


class TelemtApiError(Exception):
    """Base class for all telemt API errors."""

    def __init__(self, message: str = "", status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class UserExistsError(TelemtApiError):
    """409 user_exists — the username is already registered."""


class UserNotFoundError(TelemtApiError):
    """404 not_found — no user with this username."""


class LastUserForbiddenError(TelemtApiError):
    """409 last_user_forbidden — cannot delete the last remaining user."""


class ApiUnavailableError(TelemtApiError):
    """Network error, 500, or any unrecoverable server-side failure."""


class ApiUnauthorizedError(TelemtApiError):
    """401/403 — invalid or missing Authorization token."""
