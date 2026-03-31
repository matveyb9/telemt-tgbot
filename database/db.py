"""Database access layer using aiosqlite."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import aiosqlite

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS users (
    tg_id       INTEGER PRIMARY KEY,
    telemt_username TEXT NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS bans (
    tg_id       INTEGER PRIMARY KEY,
    reason      TEXT,
    banned_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    banned_by   INTEGER
);
"""


@dataclass
class UserRecord:
    tg_id: int
    telemt_username: str
    created_at: datetime


@dataclass
class BanRecord:
    tg_id: int
    reason: str | None
    banned_at: datetime
    banned_by: int | None


class Database:
    """Thin async wrapper around an SQLite database file."""

    def __init__(self, db_path: str) -> None:
        self._path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(_DDL)
        await self._conn.commit()
        logger.info("Database connected: %s", self._path)

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected. Call connect() first.")
        return self._conn

    # ------------------------------------------------------------------
    # Users table
    # ------------------------------------------------------------------

    async def upsert_user(self, tg_id: int, telemt_username: str) -> None:
        await self.conn.execute(
            """
            INSERT INTO users (tg_id, telemt_username)
            VALUES (?, ?)
            ON CONFLICT(tg_id) DO UPDATE SET telemt_username = excluded.telemt_username
            """,
            (tg_id, telemt_username),
        )
        await self.conn.commit()

    async def get_user(self, tg_id: int) -> UserRecord | None:
        async with self.conn.execute(
            "SELECT tg_id, telemt_username, created_at FROM users WHERE tg_id = ?",
            (tg_id,),
        ) as cur:
            row = await cur.fetchone()
            if row is None:
                return None
            return UserRecord(
                tg_id=row["tg_id"],
                telemt_username=row["telemt_username"],
                created_at=datetime.fromisoformat(str(row["created_at"])),
            )

    async def delete_user(self, tg_id: int) -> None:
        await self.conn.execute("DELETE FROM users WHERE tg_id = ?", (tg_id,))
        await self.conn.commit()

    async def list_users(self) -> list[UserRecord]:
        async with self.conn.execute(
            "SELECT tg_id, telemt_username, created_at FROM users ORDER BY created_at DESC"
        ) as cur:
            rows = await cur.fetchall()
            return [
                UserRecord(
                    tg_id=r["tg_id"],
                    telemt_username=r["telemt_username"],
                    created_at=datetime.fromisoformat(str(r["created_at"])),
                )
                for r in rows
            ]

    # ------------------------------------------------------------------
    # Bans table
    # ------------------------------------------------------------------

    async def ban_user(
        self,
        tg_id: int,
        reason: str | None = None,
        banned_by: int | None = None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO bans (tg_id, reason, banned_by)
            VALUES (?, ?, ?)
            ON CONFLICT(tg_id) DO UPDATE SET
                reason = excluded.reason,
                banned_at = CURRENT_TIMESTAMP,
                banned_by = excluded.banned_by
            """,
            (tg_id, reason, banned_by),
        )
        await self.conn.commit()

    async def unban_user(self, tg_id: int) -> bool:
        """Return True if a ban record existed and was removed."""
        cur = await self.conn.execute(
            "DELETE FROM bans WHERE tg_id = ?", (tg_id,)
        )
        await self.conn.commit()
        return (cur.rowcount or 0) > 0

    async def is_banned(self, tg_id: int) -> bool:
        async with self.conn.execute(
            "SELECT 1 FROM bans WHERE tg_id = ?", (tg_id,)
        ) as cur:
            return await cur.fetchone() is not None

    async def get_ban(self, tg_id: int) -> BanRecord | None:
        async with self.conn.execute(
            "SELECT tg_id, reason, banned_at, banned_by FROM bans WHERE tg_id = ?",
            (tg_id,),
        ) as cur:
            row = await cur.fetchone()
            if row is None:
                return None
            return BanRecord(
                tg_id=row["tg_id"],
                reason=row["reason"],
                banned_at=datetime.fromisoformat(str(row["banned_at"])),
                banned_by=row["banned_by"],
            )
