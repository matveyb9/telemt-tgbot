"""Custom aiogram filters."""

from __future__ import annotations

from aiogram.filters import BaseFilter
from aiogram.types import Message

from config import get_settings


class IsAdmin(BaseFilter):
    """Pass only if the message sender is listed in ADMIN_IDS.

    Applied at router level so non-admin messages are not silently ignored —
    the router simply doesn't match them and they fall through to the default
    handler (or are dropped by aiogram if no handler matches).
    """

    async def __call__(self, message: Message) -> bool:
        if not message.from_user:
            return False
        return message.from_user.id in get_settings().admin_ids
