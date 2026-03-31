"""Tests for admin-module helpers: _safe_chunks and IsAdmin filter."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.handlers.admin import _safe_chunks


# ── _safe_chunks ───────────────────────────────────────────────────────────────


def test_safe_chunks_short_text_single_chunk():
    text = "line1\nline2\nline3"
    chunks = _safe_chunks(text, limit=200)
    assert chunks == [text]


def test_safe_chunks_splits_on_newlines():
    # Each line is 100 chars. Limit 250 → first chunk = lines 0+1 (200), second = line 2.
    line = "x" * 100
    text = "\n".join([line] * 3)
    chunks = _safe_chunks(text, limit=250)
    assert len(chunks) == 2
    assert chunks[0] == f"{line}\n{line}"
    assert chunks[1] == line


def test_safe_chunks_never_splits_inside_line():
    # A single long line must be emitted as-is (one chunk), even if it exceeds limit.
    long_line = "<code>" + "a" * 5000 + "</code>"
    chunks = _safe_chunks(long_line, limit=100)
    assert len(chunks) == 1
    assert chunks[0] == long_line


def test_safe_chunks_exact_limit_fits():
    line = "a" * 50
    text = "\n".join([line] * 2)  # 50 + 1 + 50 = 101 chars
    chunks = _safe_chunks(text, limit=101)
    assert len(chunks) == 1


def test_safe_chunks_empty_text():
    chunks = _safe_chunks("", limit=100)
    assert chunks == [""]


def test_safe_chunks_preserves_html_tags():
    """Simulate a real /listusers output and verify tags are never split."""
    lines = [
        "👥 <b>Список пользователей telemt:</b>\n",
        "• <code>tg_111</code> (tg: <code>111</code>)",
        "  🔗 соед: 2 | 🌐 ip: 1 | 📦 1.5 MB",
        "• <code>tg_222</code> (tg: <code>222</code>)",
        "  🔗 соед: 0 | 🌐 ip: 0 | 📦 0.0 B",
    ]
    text = "\n".join(lines)
    chunks = _safe_chunks(text, limit=4000)
    # All content should still be there
    rejoined = "\n".join(chunks)
    assert "<code>tg_111</code>" in rejoined
    assert "<code>tg_222</code>" in rejoined


# ── IsAdmin filter ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_is_admin_allows_admin():
    from bot.filters import IsAdmin

    message = MagicMock()
    message.from_user = MagicMock()
    message.from_user.id = 42

    with patch("bot.filters.get_settings") as mock_settings:
        mock_settings.return_value.admin_ids = [42, 99]
        result = await IsAdmin()(message)

    assert result is True


@pytest.mark.asyncio
async def test_is_admin_blocks_non_admin():
    from bot.filters import IsAdmin

    message = MagicMock()
    message.from_user = MagicMock()
    message.from_user.id = 1234

    with patch("bot.filters.get_settings") as mock_settings:
        mock_settings.return_value.admin_ids = [42, 99]
        result = await IsAdmin()(message)

    assert result is False


@pytest.mark.asyncio
async def test_is_admin_no_from_user():
    from bot.filters import IsAdmin

    message = MagicMock()
    message.from_user = None
    result = await IsAdmin()(message)
    assert result is False
