#!/usr/bin/env python3
"""
Скрипт импорта существующих пользователей telemt в БД бота.

Запрашивает GET /v1/users у сервера telemt, фильтрует пользователей
с именем вида tg_<число>, извлекает tg_id и записывает в таблицу users.

Использование:
    python scripts/import_existing_users.py [--dry-run]

Переменные окружения (из .env или явно):
    TELEMT_API_URL, TELEMT_AUTH_TOKEN, DB_PATH
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

# Allow running from repo root without installing the package
sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv не обязателен


async def main(dry_run: bool) -> None:
    api_url = os.environ.get("TELEMT_API_URL", "http://127.0.0.1:9091").rstrip("/")
    auth_token = os.environ.get("TELEMT_AUTH_TOKEN", "")
    db_path = os.environ.get("DB_PATH", "./data/bot.db")

    if not auth_token:
        print("❌ Переменная TELEMT_AUTH_TOKEN не задана.", file=sys.stderr)
        sys.exit(1)

    print(f"▶ Подключение к telemt: {api_url}")
    print(f"▶ База данных: {db_path}")
    if dry_run:
        print("▶ Режим --dry-run: изменения в БД не будут сохранены\n")

    # 1. Получаем список пользователей с сервера
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{api_url}/v1/users",
            headers={"Authorization": auth_token},
        )
        resp.raise_for_status()
        body = resp.json()

    if not body.get("ok"):
        print(f"❌ Ошибка API: {body}", file=sys.stderr)
        sys.exit(1)

    all_users: list[dict] = body.get("data", [])
    print(f"  Пользователей на сервере: {len(all_users)}")

    # 2. Фильтруем только tg_<число>
    to_import: list[tuple[int, str]] = []
    skipped: list[str] = []

    for u in all_users:
        username: str = u.get("username", "")
        if username.startswith("tg_") and username[3:].isdigit():
            tg_id = int(username[3:])
            to_import.append((tg_id, username))
        else:
            skipped.append(username)

    if skipped:
        print(f"  Пропущено (не формат tg_<id>): {', '.join(skipped)}")

    if not to_import:
        print("\nℹ️  Нет пользователей для импорта.")
        return

    print(f"\n  Будет импортировано: {len(to_import)} пользователей")
    for tg_id, username in to_import:
        print(f"    tg_id={tg_id}  username={username}")

    if dry_run:
        print("\n✅ Dry-run завершён. Запустите без --dry-run для реального импорта.")
        return

    # 3. Записываем в БД
    import aiosqlite

    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(db_path) as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                tg_id           INTEGER PRIMARY KEY,
                telemt_username TEXT NOT NULL,
                created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.commit()

        inserted = 0
        updated = 0

        for tg_id, username in to_import:
            async with conn.execute(
                "SELECT telemt_username FROM users WHERE tg_id = ?", (tg_id,)
            ) as cur:
                existing = await cur.fetchone()

            await conn.execute(
                """
                INSERT INTO users (tg_id, telemt_username)
                VALUES (?, ?)
                ON CONFLICT(tg_id) DO UPDATE SET telemt_username = excluded.telemt_username
                """,
                (tg_id, username),
            )

            if existing:
                updated += 1
                print(f"  ↻ Обновлён: tg_id={tg_id}")
            else:
                inserted += 1
                print(f"  ✓ Добавлен:  tg_id={tg_id}")

        await conn.commit()

    print(f"\n✅ Готово: добавлено {inserted}, обновлено {updated}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import existing telemt users into bot DB")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be imported without writing to the database",
    )
    args = parser.parse_args()
    asyncio.run(main(dry_run=args.dry_run))
