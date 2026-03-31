"""Handlers for administrator commands.

The router uses IsAdmin as a message filter so every handler in this module
is only reachable by users listed in ADMIN_IDS.  Non-admin users who type an
admin command get no response at all — the router simply does not match them.
If you prefer an explicit "Permission denied" reply, add a catch-all handler
in the user router that fires for unknown commands.
"""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from api import ApiUnavailableError, LastUserForbiddenError, TelemtApiError, UserNotFoundError
from api.client import TelemtClient
from bot.filters import IsAdmin
from database import Database
from utils import format_bytes

logger = logging.getLogger(__name__)

# Fix #6: IsAdmin filter applied at router level — all handlers here are
# admin-only without per-handler boilerplate or silent returns for non-admins.
router = Router(name="admin")
router.message.filter(IsAdmin())

_ERR_UNAVAILABLE = "⚠️ Сервер прокси временно недоступен. Попробуйте через несколько минут."
_ERR_GENERIC = "❌ Произошла ошибка. Мы уже разбираемся."


def _parse_tg_id(args: list[str], position: int = 0) -> int | None:
    try:
        return int(args[position])
    except (IndexError, ValueError):
        return None


# ── /ban ───────────────────────────────────────────────────────────────────────


@router.message(Command("ban"))
async def cmd_ban(message: Message, db: Database) -> None:
    parts = (message.text or "").split(maxsplit=2)
    target_id = _parse_tg_id(parts, 1)
    if target_id is None:
        await message.answer("❌ Использование: /ban <tg_id> [причина]")
        return

    reason = parts[2] if len(parts) > 2 else None
    await db.ban_user(tg_id=target_id, reason=reason, banned_by=message.from_user.id)  # type: ignore[union-attr]
    reason_text = f"\nПричина: {reason}" if reason else ""
    await message.answer(
        f"🚫 Пользователь <code>{target_id}</code> заблокирован.{reason_text}",
        parse_mode="HTML",
    )


# ── /unban ─────────────────────────────────────────────────────────────────────


@router.message(Command("unban"))
async def cmd_unban(message: Message, db: Database) -> None:
    parts = (message.text or "").split()
    target_id = _parse_tg_id(parts, 1)
    if target_id is None:
        await message.answer("❌ Использование: /unban <tg_id>")
        return

    removed = await db.unban_user(target_id)
    if removed:
        await message.answer(
            f"✅ Пользователь <code>{target_id}</code> разблокирован.", parse_mode="HTML"
        )
    else:
        await message.answer(
            f"ℹ️ Пользователь <code>{target_id}</code> не был в бан-листе.", parse_mode="HTML"
        )


# ── /listusers ─────────────────────────────────────────────────────────────────


def _safe_chunks(text: str, limit: int = 4000) -> list[str]:
    """Split *text* on newlines so Telegram HTML tags are never split mid-tag.

    Fix #7: naive byte-slicing can cut inside <code>...</code> tags, causing
    TelegramBadRequest: can't parse entities.  Instead we accumulate whole
    lines and flush when the next line would exceed the limit.
    """
    chunks: list[str] = []
    current_lines: list[str] = []
    current_len = 0

    for line in text.split("\n"):
        # +1 for the newline that joins them
        addition = len(line) + (1 if current_lines else 0)
        if current_lines and current_len + addition > limit:
            chunks.append("\n".join(current_lines))
            current_lines = [line]
            current_len = len(line)
        else:
            current_lines.append(line)
            current_len += addition

    if current_lines:
        chunks.append("\n".join(current_lines))

    return chunks


@router.message(Command("listusers"))
async def cmd_listusers(message: Message, telemt_client: TelemtClient, db: Database) -> None:
    try:
        api_users = await telemt_client.list_users()
    except ApiUnavailableError:
        await message.answer(_ERR_UNAVAILABLE)
        return
    except TelemtApiError:
        logger.exception("Unexpected API error in /listusers")
        await message.answer(_ERR_GENERIC)
        return

    if not api_users:
        await message.answer("ℹ️ На сервере нет зарегистрированных пользователей.")
        return

    db_users = await db.list_users()
    username_to_tg: dict[str, int] = {u.telemt_username: u.tg_id for u in db_users}

    lines: list[str] = ["👥 <b>Список пользователей telemt:</b>\n"]
    for u in api_users:
        tg_id = username_to_tg.get(u.username, "?")
        traffic = format_bytes(u.total_octets)
        lines.append(
            f"• <code>{u.username}</code> (tg: <code>{tg_id}</code>)\n"
            f"  🔗 соед: {u.current_connections} | 🌐 ip: {u.active_unique_ips} | 📦 {traffic}"
        )

    for chunk in _safe_chunks("\n".join(lines)):
        await message.answer(chunk, parse_mode="HTML")


# ── /stats ─────────────────────────────────────────────────────────────────────


@router.message(Command("stats"))
async def cmd_stats(message: Message, telemt_client: TelemtClient, db: Database) -> None:
    try:
        health = await telemt_client.health()
        users = await telemt_client.list_users()
    except ApiUnavailableError:
        await message.answer(_ERR_UNAVAILABLE)
        return
    except TelemtApiError:
        logger.exception("Unexpected API error in /stats")
        await message.answer(_ERR_GENERIC)
        return

    total_connections = sum(u.current_connections for u in users)
    total_traffic = format_bytes(sum(u.total_octets for u in users))
    total_ips = sum(u.active_unique_ips for u in users)
    ro_status = "🔒 read-only" if health.read_only else "✅ read-write"
    db_users_count = len(await db.list_users())

    await message.answer(
        f"📈 <b>Статистика сервера telemt</b>\n\n"
        f"🟢 Статус: {health.status} ({ro_status})\n"
        f"👥 Пользователей на сервере: <b>{len(users)}</b>\n"
        f"🗃 Пользователей в БД бота: <b>{db_users_count}</b>\n"
        f"🔗 Активных соединений: <b>{total_connections}</b>\n"
        f"🌐 Уникальных IP: <b>{total_ips}</b>\n"
        f"📦 Суммарный трафик: <b>{total_traffic}</b>",
        parse_mode="HTML",
    )


# ── /deleteuser ────────────────────────────────────────────────────────────────


@router.message(Command("deleteuser"))
async def cmd_deleteuser(
    message: Message, telemt_client: TelemtClient, db: Database
) -> None:
    parts = (message.text or "").split()
    target_id = _parse_tg_id(parts, 1)
    if target_id is None:
        await message.answer("❌ Использование: /deleteuser <tg_id>")
        return

    try:
        await telemt_client.delete_user(target_id)
        await db.delete_user(target_id)
        await message.answer(
            f"🗑 Пользователь <code>{target_id}</code> удалён с сервера.", parse_mode="HTML"
        )
    except UserNotFoundError:
        await message.answer(
            f"ℹ️ Пользователь <code>{target_id}</code> не найден на сервере.", parse_mode="HTML"
        )
    except LastUserForbiddenError:
        await message.answer(
            "❌ Нельзя удалить последнего пользователя на сервере (ограничение telemt)."
        )
    except ApiUnavailableError:
        await message.answer(_ERR_UNAVAILABLE)
    except TelemtApiError:
        logger.exception("Unexpected API error in /deleteuser for tg_id=%s", target_id)
        await message.answer(_ERR_GENERIC)
