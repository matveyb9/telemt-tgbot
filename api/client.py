"""Async HTTP client for the telemt MTProto proxy REST API."""

from __future__ import annotations

import logging

import httpx

from api.exceptions import (
    ApiUnavailableError,
    ApiUnauthorizedError,
    LastUserForbiddenError,
    TelemtApiError,
    UserExistsError,
    UserNotFoundError,
)
from api.models import CreateUserResponse, HealthData, UserInfo

logger = logging.getLogger(__name__)

# Telemt error codes returned in JSON body
_ERR_USER_EXISTS = "user_exists"
_ERR_NOT_FOUND = "not_found"
_ERR_LAST_USER = "last_user_forbidden"

# Fix #9: _request returns dict OR list depending on endpoint.
# Use the correct union type so callers aren't surprised.
_ApiData = dict | list


def _make_username(tg_id: int) -> str:
    return f"tg_{tg_id}"


def _extract_error_code(body: dict) -> str:
    """Pull the error code string from whatever shape the API returns it in."""
    err = body.get("error", "")
    if isinstance(err, dict):
        return err.get("code", "")
    return str(err)


class TelemtClient:
    """Async wrapper around the telemt REST API.

    Lifetime: create once per application, share via dependency injection.
    Call ``aclose()`` on shutdown (or use as an async context manager).
    """

    def __init__(self, base_url: str, auth_token: str, timeout: float = 10.0) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": auth_token,
                "Content-Type": "application/json",
            },
            timeout=timeout,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _request(self, method: str, path: str, **kwargs) -> _ApiData:
        """Execute an HTTP request and map errors to domain exceptions.

        Returns the ``data`` field from the API envelope, which may be a
        ``dict`` (single resource) or a ``list`` (collection endpoints).
        """
        try:
            resp = await self._client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise ApiUnavailableError(f"Network error: {exc}") from exc

        if resp.status_code in (401, 403):
            raise ApiUnauthorizedError(
                "Invalid or missing Authorization token.", status_code=resp.status_code
            )

        if resp.status_code == 500:
            raise ApiUnavailableError(
                f"Server returned 500: {resp.text}", status_code=500
            )

        try:
            body: dict = resp.json()
        except Exception as exc:
            raise ApiUnavailableError(
                f"Non-JSON response ({resp.status_code}): {resp.text}"
            ) from exc

        # Map well-known error codes to typed exceptions
        if not body.get("ok"):
            err_code = _extract_error_code(body)
            if resp.status_code == 404 or err_code == _ERR_NOT_FOUND:
                raise UserNotFoundError(err_code, status_code=resp.status_code)
            if resp.status_code == 409 and err_code == _ERR_USER_EXISTS:
                raise UserExistsError(err_code, status_code=resp.status_code)
            if resp.status_code == 409 and err_code == _ERR_LAST_USER:
                raise LastUserForbiddenError(err_code, status_code=resp.status_code)
            raise TelemtApiError(
                f"API error {resp.status_code}: {body}", status_code=resp.status_code
            )

        return body.get("data", {})

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def create_user(self, tg_id: int, max_unique_ips: int = 3) -> CreateUserResponse:
        """POST /v1/users — create a new proxy user for the given Telegram ID."""
        username = _make_username(tg_id)
        data = await self._request(
            "POST",
            "/v1/users",
            json={"username": username, "max_unique_ips": max_unique_ips},
        )
        assert isinstance(data, dict)
        # Normalize: some telemt versions nest UserInfo under "user", others return flat
        user_data = data.get("user", data)
        return CreateUserResponse(
            user=UserInfo(**{k: v for k, v in user_data.items() if k in UserInfo.model_fields}),
            secret=data.get("secret", ""),
        )

    async def get_user(self, tg_id: int) -> UserInfo:
        """GET /v1/users/{username} — fetch user info by Telegram ID."""
        username = _make_username(tg_id)
        data = await self._request("GET", f"/v1/users/{username}")
        assert isinstance(data, dict)
        return UserInfo(**{k: v for k, v in data.items() if k in UserInfo.model_fields})

    async def delete_user(self, tg_id: int) -> str:
        """DELETE /v1/users/{username} — remove user from the proxy server."""
        username = _make_username(tg_id)
        data = await self._request("DELETE", f"/v1/users/{username}")
        return str(data)

    async def list_users(self) -> list[UserInfo]:
        """GET /v1/users — return all registered proxy users."""
        data = await self._request("GET", "/v1/users")
        if isinstance(data, list):
            return [
                UserInfo(**{k: v for k, v in u.items() if k in UserInfo.model_fields})
                for u in data
            ]
        return []

    async def health(self) -> HealthData:
        """GET /v1/health — server health check."""
        data = await self._request("GET", "/v1/health")
        assert isinstance(data, dict)
        return HealthData(**data)

    async def get_or_create_user(self, tg_id: int, max_unique_ips: int = 3) -> UserInfo:
        """Return existing user info or create a new user, handling race conditions."""
        try:
            return await self.get_user(tg_id)
        except UserNotFoundError:
            pass

        try:
            result = await self.create_user(tg_id, max_unique_ips)
            return result.user
        except UserExistsError:
            # Race condition: another request created the user between GET and POST
            logger.warning("Race condition for tg_id=%s, re-fetching.", tg_id)
            return await self.get_user(tg_id)

    # ------------------------------------------------------------------
    # Context manager support
    # ------------------------------------------------------------------

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "TelemtClient":
        return self

    async def __aexit__(self, *_) -> None:
        await self.aclose()
