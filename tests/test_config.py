"""Tests for config.py — SecretStr masking and validation."""

from __future__ import annotations

import pytest
from pydantic import SecretStr


def _make_settings(**overrides):
    """Instantiate Settings with required fields + optional overrides."""
    from config import Settings

    defaults = {
        "bot_token": "123:ABC",
        "telemt_auth_token": "supersecret",
        "admin_ids": "1,2,3",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_bot_token_is_secret_str():
    s = _make_settings()
    assert isinstance(s.bot_token, SecretStr)


def test_secret_not_in_repr():
    s = _make_settings(bot_token="SHOULD_NOT_APPEAR")
    assert "SHOULD_NOT_APPEAR" not in repr(s)
    assert "SHOULD_NOT_APPEAR" not in str(s)


def test_get_secret_value_works():
    s = _make_settings(bot_token="real_token_value")
    assert s.bot_token.get_secret_value() == "real_token_value"


def test_auth_token_is_secret_str():
    s = _make_settings(telemt_auth_token="mysecret")
    assert isinstance(s.telemt_auth_token, SecretStr)
    assert "mysecret" not in repr(s)


def test_admin_ids_parsed_from_string():
    s = _make_settings(admin_ids="10,20,30")
    assert s.admin_ids == [10, 20, 30]


def test_admin_ids_empty_string():
    s = _make_settings(admin_ids="")
    assert s.admin_ids == []


def test_trailing_slash_stripped():
    s = _make_settings(telemt_api_url="http://localhost:9091/")
    assert s.telemt_api_url == "http://localhost:9091"


def test_log_level_uppercased():
    s = _make_settings(log_level="debug")
    assert s.log_level == "DEBUG"


def test_log_level_invalid_raises():
    with pytest.raises(Exception):
        _make_settings(log_level="VERBOSE")
