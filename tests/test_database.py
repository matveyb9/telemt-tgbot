"""Tests for the Database class (uses an in-memory SQLite database)."""

from __future__ import annotations

import pytest
import pytest_asyncio

from database.db import Database


@pytest_asyncio.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    await d.connect()
    yield d
    await d.close()


# ── users table ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_upsert_and_get_user(db: Database):
    await db.upsert_user(111, "tg_111")
    record = await db.get_user(111)
    assert record is not None
    assert record.tg_id == 111
    assert record.telemt_username == "tg_111"


@pytest.mark.asyncio
async def test_upsert_updates_existing(db: Database):
    await db.upsert_user(111, "tg_111")
    await db.upsert_user(111, "tg_111_updated")
    record = await db.get_user(111)
    assert record.telemt_username == "tg_111_updated"


@pytest.mark.asyncio
async def test_get_user_missing(db: Database):
    record = await db.get_user(9999)
    assert record is None


@pytest.mark.asyncio
async def test_delete_user(db: Database):
    await db.upsert_user(222, "tg_222")
    await db.delete_user(222)
    assert await db.get_user(222) is None


@pytest.mark.asyncio
async def test_list_users(db: Database):
    await db.upsert_user(1, "tg_1")
    await db.upsert_user(2, "tg_2")
    users = await db.list_users()
    ids = {u.tg_id for u in users}
    assert {1, 2} == ids


# ── bans table ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ban_and_is_banned(db: Database):
    assert not await db.is_banned(333)
    await db.ban_user(333, reason="spam", banned_by=1)
    assert await db.is_banned(333)


@pytest.mark.asyncio
async def test_unban(db: Database):
    await db.ban_user(444)
    removed = await db.unban_user(444)
    assert removed is True
    assert not await db.is_banned(444)


@pytest.mark.asyncio
async def test_unban_nonexistent(db: Database):
    removed = await db.unban_user(9999)
    assert removed is False


@pytest.mark.asyncio
async def test_get_ban_record(db: Database):
    await db.ban_user(555, reason="flood", banned_by=10)
    record = await db.get_ban(555)
    assert record is not None
    assert record.tg_id == 555
    assert record.reason == "flood"
    assert record.banned_by == 10


@pytest.mark.asyncio
async def test_ban_upserts(db: Database):
    """Re-banning should update the reason without duplication."""
    await db.ban_user(666, reason="first")
    await db.ban_user(666, reason="second")
    record = await db.get_ban(666)
    assert record.reason == "second"
