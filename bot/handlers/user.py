"""Handlers for regular (non-admin) user commands and callbacks."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from api import (
    ApiUnavailableError,
    TelemtApiError,
    UserNotFoundError,
)
from api.client import TelemtClient
from bot.keyboards import get_access_keyboard, get_revoke_confirm_keyboard
from config import get_settings
from database import Database
from utils import format_bytes, generate_qr, tg_link_to_https

logger = logging.getLogger(__name__)
router = Router(name="user")

# ── Texts ──────────────────────────────────────────────────────────────────────

_WELCOME = (
    "👋 Привет, {name}!\n\n"
    "Этот бот выдаёт доступ к MTProto-прокси для стабильной работы Telegram.\n\n"
    "Нажми кнопку ниже, чтобы получить свои данные подключения."
)

_HELP = (
    "📖 <b>Как подключиться к прокси?</b>\n\n"
    "1. Нажми <b>🔑 Получить доступ</b> — бот пришлёт QR-код и ссылку.\n"
    "2. Открой ссылку <code>tg://proxy?...</code> в Telegram или отсканируй QR.\n"
    "3. Telegram спросит подтверждение — нажми <b>Включить прокси</b>.\n\n"
    "<b>Команды:</b>\n"
    "/start — главное меню\n"
    "/status — статистика твоего соединения\n"
    "/revoke — удалить свой доступ\n"
    "/help — эта справка"
)

_ACCESS_TEXT = (
    "🔐 <b>Твои данные для подключения к MTProto-прокси</b>\n\n"
    "📎 <b>Ссылка для браузера:</b>\n"
    "<a href=\"{https_link}\">{https_link}</a>\n\n"
    "📱 <b>Прямая ссылка для Telegram:</b>\n"
    "<code>{tg_link}</code>\n\n"
    "ℹ️ Нажми на прямую ссылку или отсканируй QR-код, чтобы добавить прокси в Telegram."
)

_STATUS_NOT_FOUND = (
    "ℹ️ У тебя пока нет активного доступа.\n"
    "Нажми /start, чтобы получить его."
)

_REVOKE_CONFIRM = (
    "⚠️ Ты уверен, что хочешь удалить свой доступ к прокси?\n"
    "После этого подключение будет разорвано."
)

_REVOKE_DONE = "✅ Доступ удалён. Чтобы получить новый, нажми /start."
_REVOKE_CANCELED = "👍 Отмена. Твой доступ остаётся активным."

_ERR_NO_TLS = (
    "❌ Сервер прокси не настроил TLS-ссылки. "
    "Пожалуйста, сообщите администратору."
)
_ERR_UNAVAILABLE = (
    "⚠️ Сервер прокси временно недоступен. Попробуйте через несколько минут."
)
_ERR_GENERIC = "❌ Произошла ошибка. Мы уже разбираемся."


# ── Helpers ────────────────────────────────────────────────────────────────────


async def _send_proxy_access(message: Message, tg_id: int, api: TelemtClient, db: Database) -> None:
    """Core routine: get or create user, send QR + link message."""
    settings = get_settings()

    user_info = await api.get_or_create_user(tg_id, max_unique_ips=settings.max_unique_ips)

    tls_links = user_info.links.tls
    if not tls_links:
        await message.answer(_ERR_NO_TLS)
        return

    tg_link = tls_links[0]
    https_link = tg_link_to_https(tg_link)

    qr_bytes = generate_qr(tg_link)
    photo = BufferedInputFile(qr_bytes, filename="proxy_qr.png")

    await message.answer_photo(
        photo=photo,
        caption="📱 Отсканируй QR-код в Telegram для быстрого подключения к прокси",
    )
    await message.answer(
        _ACCESS_TEXT.format(tg_link=tg_link, https_link=https_link),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )

    # Persist mapping tg_id → username
    await db.upsert_user(tg_id, user_info.username)


# ── Command handlers ────────────────────────────────────────────────────────────


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    name = message.from_user.first_name if message.from_user else "друг"
    await message.answer(
        _WELCOME.format(name=name),
        reply_markup=get_access_keyboard(),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(_HELP, parse_mode="HTML")


@router.message(Command("status"))
async def cmd_status(message: Message, telemt_client: TelemtClient) -> None:
    tg_id = message.from_user.id  # type: ignore[union-attr]
    try:
        info = await telemt_client.get_user(tg_id)
    except UserNotFoundError:
        await message.answer(_STATUS_NOT_FOUND)
        return
    except ApiUnavailableError:
        await message.answer(_ERR_UNAVAILABLE)
        return
    except TelemtApiError:
        logger.exception("Unexpected API error in /status for tg_id=%s", tg_id)
        await message.answer(_ERR_GENERIC)
        return

    traffic = format_bytes(info.total_octets)
    await message.answer(
        f"📊 <b>Статус твоего прокси-соединения</b>\n\n"
        f"👤 Пользователь: <code>{info.username}</code>\n"
        f"🔗 Активных соединений: <b>{info.current_connections}</b>\n"
        f"🌐 Уникальных IP: <b>{info.active_unique_ips}</b>\n"
        f"📦 Трафик: <b>{traffic}</b>",
        parse_mode="HTML",
    )


@router.message(Command("revoke"))
async def cmd_revoke(message: Message) -> None:
    await message.answer(_REVOKE_CONFIRM, reply_markup=get_revoke_confirm_keyboard())


# ── Callback handlers ──────────────────────────────────────────────────────────


@router.callback_query(F.data == "get_access")
async def cb_get_access(
    callback: CallbackQuery,
    telemt_client: TelemtClient,
    db: Database,
) -> None:
    await callback.answer()
    tg_id = callback.from_user.id
    try:
        await _send_proxy_access(callback.message, tg_id, telemt_client, db)  # type: ignore[arg-type]
    except ApiUnavailableError:
        await callback.message.answer(_ERR_UNAVAILABLE)  # type: ignore[union-attr]
    except TelemtApiError:
        logger.exception("Unexpected API error in get_access for tg_id=%s", tg_id)
        await callback.message.answer(_ERR_GENERIC)  # type: ignore[union-attr]


@router.callback_query(F.data == "revoke_confirm")
async def cb_revoke_confirm(
    callback: CallbackQuery,
    telemt_client: TelemtClient,
    db: Database,
) -> None:
    await callback.answer()
    tg_id = callback.from_user.id
    try:
        await telemt_client.delete_user(tg_id)
        await db.delete_user(tg_id)
        await callback.message.edit_text(_REVOKE_DONE)  # type: ignore[union-attr]
    except UserNotFoundError:
        await callback.message.edit_text("ℹ️ У тебя нет активного доступа для удаления.")  # type: ignore[union-attr]
    except ApiUnavailableError:
        await callback.message.answer(_ERR_UNAVAILABLE)  # type: ignore[union-attr]
    except TelemtApiError:
        logger.exception("Unexpected API error in revoke_confirm for tg_id=%s", tg_id)
        await callback.message.answer(_ERR_GENERIC)  # type: ignore[union-attr]


@router.callback_query(F.data == "revoke_cancel")
async def cb_revoke_cancel(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.edit_text(_REVOKE_CANCELED)  # type: ignore[union-attr]
