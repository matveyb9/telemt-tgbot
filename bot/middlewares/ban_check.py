"""Middleware that silently drops updates from banned Telegram users."""

from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject, Update

from database import Database

logger = logging.getLogger(__name__)

_BAN_MESSAGE = (
    "🚫 Ваш аккаунт заблокирован и не имеет доступа к этому боту.\n"
    "Если вы считаете, что это ошибка, свяжитесь с администратором."
)

# Fix #3: notify banned user at most once per this many seconds to prevent
# a DoS where a flood of messages triggers unlimited outbound bot.send_message calls.
_NOTIFY_COOLDOWN_SECONDS = 60


def _extract_tg_id(event: TelegramObject) -> int | None:
    """Extract the sender's Telegram ID from any supported update type.

    Fix #5: covers message, edited_message, callback_query, inline_query,
    and channel_post — not just message + callback_query.
    """
    if not isinstance(event, Update):
        return None
    for src in (
        event.message,
        event.edited_message,
        event.channel_post,
        event.edited_channel_post,
    ):
        if src and src.from_user:
            return src.from_user.id
    if event.callback_query and event.callback_query.from_user:
        return event.callback_query.from_user.id
    if event.inline_query and event.inline_query.from_user:
        return event.inline_query.from_user.id
    if event.chosen_inline_result and event.chosen_inline_result.from_user:
        return event.chosen_inline_result.from_user.id
    return None


class BanCheckMiddleware(BaseMiddleware):
    """Reject every incoming update if the sender is in the bans table."""

    def __init__(self, db: Database) -> None:
        self._db = db
        # Fix #3: per-user timestamp of last ban notification sent
        self._last_notified: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_id = _extract_tg_id(event)

        if tg_id and await self._db.is_banned(tg_id):
            logger.info("Blocked update from banned user tg_id=%s", tg_id)

            now = time.monotonic()
            last = self._last_notified.get(tg_id, 0.0)

            if now - last >= _NOTIFY_COOLDOWN_SECONDS:
                self._last_notified[tg_id] = now
                bot = data.get("bot")
                if bot:
                    try:
                        await bot.send_message(tg_id, _BAN_MESSAGE)
                    except Exception:
                        pass

            # Fix #4: acknowledge callback queries so Telegram removes the spinner
            if isinstance(event, Update) and event.callback_query:
                try:
                    await event.callback_query.answer()
                except Exception:
                    pass

            return  # Stop propagation

        return await handler(event, data)
