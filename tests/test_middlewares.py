"""Tests for the in-memory RateLimitMiddleware."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.middlewares.rate_limit import RateLimitMiddleware


def _make_update(tg_id: int) -> MagicMock:
    from aiogram.types import Update

    update = MagicMock(spec=Update)
    msg = MagicMock()
    msg.from_user = MagicMock()
    msg.from_user.id = tg_id
    update.message = msg
    update.callback_query = None
    return update


@pytest.mark.asyncio
async def test_allows_requests_within_limit():
    mw = RateLimitMiddleware(max_requests=5, window_seconds=60)
    handler = AsyncMock(return_value="ok")
    event = _make_update(1)

    for _ in range(5):
        result = await mw(handler, event, {"bot": None})
        assert result == "ok"

    assert handler.call_count == 5


@pytest.mark.asyncio
async def test_blocks_on_limit_exceeded():
    mw = RateLimitMiddleware(max_requests=3, window_seconds=60)
    handler = AsyncMock(return_value="ok")
    event = _make_update(42)
    data = {"bot": None}

    # First 3 pass
    for _ in range(3):
        await mw(handler, event, data)

    # 4th should be blocked (handler not called again)
    result = await mw(handler, event, data)
    assert result is None
    assert handler.call_count == 3


@pytest.mark.asyncio
async def test_window_expires():
    """After the window elapses, the counter resets."""
    mw = RateLimitMiddleware(max_requests=2, window_seconds=1)
    handler = AsyncMock(return_value="ok")
    event = _make_update(7)
    data = {"bot": None}

    await mw(handler, event, data)
    await mw(handler, event, data)
    # Should be blocked now
    result = await mw(handler, event, data)
    assert result is None
    assert handler.call_count == 2

    # Advance time past the window
    # Patch timestamps in deque manually
    dq = mw._history[7]
    old_time = time.monotonic() - 2  # 2 seconds ago → outside 1-second window
    dq.clear()
    dq.append(old_time)
    dq.append(old_time)

    # Now should pass again
    result = await mw(handler, event, data)
    assert result == "ok"
    assert handler.call_count == 3


@pytest.mark.asyncio
async def test_different_users_independent_counters():
    mw = RateLimitMiddleware(max_requests=2, window_seconds=60)
    handler = AsyncMock(return_value="ok")
    data = {"bot": None}

    ev_a = _make_update(100)
    ev_b = _make_update(200)

    # Exhaust user 100
    await mw(handler, ev_a, data)
    await mw(handler, ev_a, data)
    blocked = await mw(handler, ev_a, data)
    assert blocked is None

    # User 200 should still be fine
    result = await mw(handler, ev_b, data)
    assert result == "ok"
