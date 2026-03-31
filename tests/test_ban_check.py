"""Tests for the updated BanCheckMiddleware.

Covers:
- notification cooldown (fix #3)
- callback_query acknowledgement (fix #4)
- all relevant update types (fix #5)
"""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from aiogram.types import Update
from bot.middlewares.ban_check import BanCheckMiddleware, _NOTIFY_COOLDOWN_SECONDS
from database.db import Database


@pytest_asyncio.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "ban_test.db"))
    await d.connect()
    yield d
    await d.close()


def _make_update(tg_id: int, kind: str = "message") -> MagicMock:
    """Build a mock Update of the requested kind."""
    update = MagicMock(spec=Update)
    user = MagicMock()
    user.id = tg_id

    update.message = None
    update.edited_message = None
    update.channel_post = None
    update.edited_channel_post = None
    update.callback_query = None
    update.inline_query = None
    update.chosen_inline_result = None

    if kind == "message":
        msg = MagicMock()
        msg.from_user = user
        update.message = msg
    elif kind == "edited_message":
        msg = MagicMock()
        msg.from_user = user
        update.edited_message = msg
    elif kind == "callback_query":
        cq = MagicMock()
        cq.from_user = user
        cq.answer = AsyncMock()
        update.callback_query = cq
    elif kind == "inline_query":
        iq = MagicMock()
        iq.from_user = user
        update.inline_query = iq

    return update


# ── Basic pass-through ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_non_banned_user_passes_through(db):
    mw = BanCheckMiddleware(db)
    handler = AsyncMock(return_value="ok")
    event = _make_update(tg_id=100, kind="message")

    result = await mw(handler, event, {"bot": None})
    assert result == "ok"
    handler.assert_called_once()


# ── Banned user is blocked ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_banned_user_is_blocked(db):
    await db.ban_user(200, reason="test")
    mw = BanCheckMiddleware(db)
    handler = AsyncMock(return_value="ok")
    bot = MagicMock()
    bot.send_message = AsyncMock()
    event = _make_update(tg_id=200, kind="message")

    result = await mw(handler, event, {"bot": bot})
    assert result is None
    handler.assert_not_called()


# ── Fix #3: notification cooldown ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ban_notification_sent_only_once_per_cooldown(db):
    await db.ban_user(300)
    mw = BanCheckMiddleware(db)
    bot = MagicMock()
    bot.send_message = AsyncMock()
    handler = AsyncMock()
    event = _make_update(tg_id=300, kind="message")
    data = {"bot": bot}

    # First call → notification sent
    await mw(handler, event, data)
    assert bot.send_message.call_count == 1

    # Immediate second call → cooldown active, no second notification
    await mw(handler, event, data)
    assert bot.send_message.call_count == 1


@pytest.mark.asyncio
async def test_ban_notification_resent_after_cooldown(db):
    await db.ban_user(301)
    mw = BanCheckMiddleware(db)
    bot = MagicMock()
    bot.send_message = AsyncMock()
    handler = AsyncMock()
    event = _make_update(tg_id=301, kind="message")
    data = {"bot": bot}

    await mw(handler, event, data)
    assert bot.send_message.call_count == 1

    # Manually expire the cooldown timestamp
    mw._last_notified[301] = time.monotonic() - _NOTIFY_COOLDOWN_SECONDS - 1

    await mw(handler, event, data)
    assert bot.send_message.call_count == 2


# ── Fix #4: callback_query answer() called on ban ─────────────────────────────


@pytest.mark.asyncio
async def test_banned_callback_query_is_answered(db):
    await db.ban_user(400)
    mw = BanCheckMiddleware(db)
    handler = AsyncMock()
    event = _make_update(tg_id=400, kind="callback_query")

    await mw(handler, event, {"bot": None})

    event.callback_query.answer.assert_called_once()


# ── Fix #5: edited_message and inline_query are also checked ─────────────────


@pytest.mark.asyncio
async def test_banned_edited_message_is_blocked(db):
    await db.ban_user(500)
    mw = BanCheckMiddleware(db)
    handler = AsyncMock()
    event = _make_update(tg_id=500, kind="edited_message")

    result = await mw(handler, event, {"bot": None})
    assert result is None
    handler.assert_not_called()


@pytest.mark.asyncio
async def test_banned_inline_query_is_blocked(db):
    await db.ban_user(600)
    mw = BanCheckMiddleware(db)
    handler = AsyncMock()
    event = _make_update(tg_id=600, kind="inline_query")

    result = await mw(handler, event, {"bot": None})
    assert result is None
    handler.assert_not_called()
