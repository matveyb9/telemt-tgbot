"""In-memory rate-limit middleware: max N requests per window per user."""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

logger = logging.getLogger(__name__)

_RATE_LIMIT_MESSAGE = (
    "🐌 Слишком много запросов. Подождите минуту и попробуйте снова."
)


class RateLimitMiddleware(BaseMiddleware):
    """Sliding-window rate limiter stored entirely in process memory.

    Default: 5 requests per 60 seconds per Telegram user.
    """

    def __init__(self, max_requests: int = 5, window_seconds: int = 60) -> None:
        self._max_requests = max_requests
        self._window = window_seconds
        # tg_id → deque of UTC timestamps (float)
        self._history: dict[int, deque[float]] = {}

    def _is_rate_limited(self, tg_id: int) -> bool:
        now = time.monotonic()
        window_start = now - self._window

        if tg_id not in self._history:
            self._history[tg_id] = deque()

        dq = self._history[tg_id]

        # Evict timestamps outside the current window
        while dq and dq[0] < window_start:
            dq.popleft()

        if len(dq) >= self._max_requests:
            return True

        dq.append(now)
        return False

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_id: int | None = None

        if isinstance(event, Update):
            if event.message and event.message.from_user:
                tg_id = event.message.from_user.id
            elif event.callback_query and event.callback_query.from_user:
                tg_id = event.callback_query.from_user.id

        if tg_id and self._is_rate_limited(tg_id):
            logger.info("Rate limit hit for tg_id=%s", tg_id)
            bot = data.get("bot")
            if bot:
                try:
                    await bot.send_message(tg_id, _RATE_LIMIT_MESSAGE)
                except Exception:
                    pass
            return  # Drop update

        return await handler(event, data)
