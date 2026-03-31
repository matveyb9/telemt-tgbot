"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
import pytest_asyncio

from database.db import Database

BASE_URL = "http://testserver:9091"
AUTH_TOKEN = "test-secret"


@pytest_asyncio.fixture
async def db(tmp_path):
    """In-memory-equivalent SQLite database for tests."""
    d = Database(str(tmp_path / "test.db"))
    await d.connect()
    yield d
    await d.close()
