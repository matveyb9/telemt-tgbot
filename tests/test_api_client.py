"""Tests for TelemtClient — covers all endpoints and error paths."""

from __future__ import annotations

import httpx
import pytest
import respx

from api.client import TelemtClient
from api.exceptions import (
    ApiUnavailableError,
    ApiUnauthorizedError,
    LastUserForbiddenError,
    UserExistsError,
    UserNotFoundError,
)

BASE_URL = "http://testserver:9091"
AUTH_TOKEN = "test-secret"

# ── Fixtures ───────────────────────────────────────────────────────────────────

USER_INFO_PAYLOAD = {
    "ok": True,
    "data": {
        "username": "tg_123",
        "links": {
            "classic": ["tg://proxy?server=1.2.3.4&port=443&secret=aabb"],
            "secure": [],
            "tls": ["tg://proxy?server=1.2.3.4&port=443&secret=eeffgg"],
        },
        "current_connections": 2,
        "total_octets": 1024000,
        "active_unique_ips": 1,
    },
}

CREATE_USER_PAYLOAD = {
    "ok": True,
    "data": {
        "user": {
            "username": "tg_123",
            "links": {
                "classic": [],
                "secure": [],
                "tls": ["tg://proxy?server=1.2.3.4&port=443&secret=eeffgg"],
            },
            "current_connections": 0,
            "total_octets": 0,
            "active_unique_ips": 0,
        },
        "secret": "deadbeef" * 4,
    },
}

LIST_USERS_PAYLOAD = {
    "ok": True,
    "data": [
        {
            "username": "tg_123",
            "links": {"classic": [], "secure": [], "tls": []},
            "current_connections": 0,
            "total_octets": 0,
            "active_unique_ips": 0,
        }
    ],
}

HEALTH_PAYLOAD = {"ok": True, "data": {"status": "ok", "read_only": False}}


# ── Helper ─────────────────────────────────────────────────────────────────────


def _client() -> TelemtClient:
    return TelemtClient(base_url=BASE_URL, auth_token=AUTH_TOKEN)


# ── get_user ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_user_success():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/users/tg_123").mock(
            return_value=httpx.Response(200, json=USER_INFO_PAYLOAD)
        )
        async with _client() as c:
            info = await c.get_user(123)

    assert info.username == "tg_123"
    assert info.current_connections == 2
    assert info.total_octets == 1_024_000
    assert info.links.tls == ["tg://proxy?server=1.2.3.4&port=443&secret=eeffgg"]


@pytest.mark.asyncio
async def test_get_user_not_found():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/users/tg_999").mock(
            return_value=httpx.Response(
                404, json={"ok": False, "error": {"code": "not_found"}}
            )
        )
        async with _client() as c:
            with pytest.raises(UserNotFoundError):
                await c.get_user(999)


@pytest.mark.asyncio
async def test_get_user_unauthorized():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/users/tg_123").mock(return_value=httpx.Response(401))
        async with _client() as c:
            with pytest.raises(ApiUnauthorizedError):
                await c.get_user(123)


# ── create_user ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_user_success():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.post("/v1/users").mock(
            return_value=httpx.Response(201, json=CREATE_USER_PAYLOAD)
        )
        async with _client() as c:
            result = await c.create_user(123, max_unique_ips=3)

    assert result.user.username == "tg_123"
    assert result.secret == "deadbeef" * 4
    assert result.user.links.tls


@pytest.mark.asyncio
async def test_create_user_conflict():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.post("/v1/users").mock(
            return_value=httpx.Response(
                409, json={"ok": False, "error": {"code": "user_exists"}}
            )
        )
        async with _client() as c:
            with pytest.raises(UserExistsError):
                await c.create_user(123)


# ── delete_user ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delete_user_success():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.delete("/v1/users/tg_123").mock(
            return_value=httpx.Response(
                200, json={"ok": True, "data": "tg_123"}
            )
        )
        async with _client() as c:
            result = await c.delete_user(123)
    assert "tg_123" in result


@pytest.mark.asyncio
async def test_delete_last_user_forbidden():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.delete("/v1/users/tg_123").mock(
            return_value=httpx.Response(
                409, json={"ok": False, "error": {"code": "last_user_forbidden"}}
            )
        )
        async with _client() as c:
            with pytest.raises(LastUserForbiddenError):
                await c.delete_user(123)


# ── list_users ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_users():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/users").mock(
            return_value=httpx.Response(200, json=LIST_USERS_PAYLOAD)
        )
        async with _client() as c:
            users = await c.list_users()
    assert len(users) == 1
    assert users[0].username == "tg_123"


# ── health ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_health():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/health").mock(
            return_value=httpx.Response(200, json=HEALTH_PAYLOAD)
        )
        async with _client() as c:
            h = await c.health()
    assert h.status == "ok"
    assert h.read_only is False


# ── get_or_create_user (race condition) ────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_or_create_user_creates_when_missing():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/users/tg_42").mock(
            return_value=httpx.Response(
                404, json={"ok": False, "error": {"code": "not_found"}}
            )
        )
        mock.post("/v1/users").mock(
            return_value=httpx.Response(201, json=CREATE_USER_PAYLOAD)
        )
        async with _client() as c:
            info = await c.get_or_create_user(42)
    assert info.username == "tg_123"


@pytest.mark.asyncio
async def test_get_or_create_user_race_condition():
    """409 on POST should trigger a re-fetch (GET)."""
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/users/tg_42").mock(
            side_effect=[
                httpx.Response(
                    404, json={"ok": False, "error": {"code": "not_found"}}
                ),
                httpx.Response(200, json=USER_INFO_PAYLOAD),
            ]
        )
        mock.post("/v1/users").mock(
            return_value=httpx.Response(
                409, json={"ok": False, "error": {"code": "user_exists"}}
            )
        )
        async with _client() as c:
            info = await c.get_or_create_user(42)
    assert info.username == "tg_123"


# ── Network errors ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_network_error_raises_unavailable():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/health").mock(side_effect=httpx.ConnectError("refused"))
        async with _client() as c:
            with pytest.raises(ApiUnavailableError):
                await c.health()


@pytest.mark.asyncio
async def test_server_500_raises_unavailable():
    with respx.mock(base_url=BASE_URL) as mock:
        mock.get("/v1/health").mock(return_value=httpx.Response(500, text="oops"))
        async with _client() as c:
            with pytest.raises(ApiUnavailableError):
                await c.health()
