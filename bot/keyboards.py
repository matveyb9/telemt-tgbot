"""Reusable aiogram inline keyboard factories."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def get_access_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔑 Получить доступ", callback_data="get_access")]
        ]
    )


def get_revoke_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Да, удалить", callback_data="revoke_confirm"),
                InlineKeyboardButton(text="❌ Отмена", callback_data="revoke_cancel"),
            ]
        ]
    )
