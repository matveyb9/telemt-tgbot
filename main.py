"""Application entry point.

Wires together the aiogram Dispatcher, middlewares, handlers,
database, and telemt API client, then starts long-polling.
"""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from api.client import TelemtClient
from bot.handlers import admin, user
from bot.middlewares import BanCheckMiddleware, RateLimitMiddleware
from config import get_settings
from database import Database

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()

    # ── Logging ──────────────────────────────────────────────────────────────
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )

    # ── Database ─────────────────────────────────────────────────────────────
    db = Database(settings.db_path)
    await db.connect()

    # ── telemt API client ─────────────────────────────────────────────────────
    api_client = TelemtClient(
        base_url=settings.telemt_api_url,
        auth_token=settings.telemt_auth_token.get_secret_value(),
    )

    # ── Bot & Dispatcher ──────────────────────────────────────────────────────
    bot = Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()

    # ── Middleware (order matters: ban check first, then rate limit) ───────────
    dp.update.outer_middleware(BanCheckMiddleware(db))
    dp.update.outer_middleware(RateLimitMiddleware(max_requests=5, window_seconds=60))

    # ── Inject shared dependencies via workflow_data ───────────────────────────
    dp["db"] = db
    dp["telemt_client"] = api_client

    # ── Routers ───────────────────────────────────────────────────────────────
    dp.include_router(user.router)
    dp.include_router(admin.router)

    logger.info("Bot starting…")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        logger.info("Shutting down…")
        await api_client.aclose()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
