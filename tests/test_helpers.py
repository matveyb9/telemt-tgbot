"""Tests for utility helpers: link conversion, QR generation, byte formatting."""

from __future__ import annotations

import pytest

from utils.helpers import format_bytes, generate_qr, tg_link_to_https


# ── tg_link_to_https ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "tg_link, expected",
    [
        (
            "tg://proxy?server=1.2.3.4&port=443&secret=ee000000000000000000000000000001",
            "https://t.me/proxy?server=1.2.3.4&port=443&secret=ee000000000000000000000000000001",
        ),
        (
            "tg://proxy?server=proxy.example.com&port=8443&secret=ddabcdef",
            "https://t.me/proxy?server=proxy.example.com&port=8443&secret=ddabcdef",
        ),
        (
            "tg://proxy?server=::1&port=80&secret=aabb",
            "https://t.me/proxy?server=::1&port=80&secret=aabb",
        ),
    ],
)
def test_tg_link_to_https(tg_link: str, expected: str):
    assert tg_link_to_https(tg_link) == expected


def test_tg_link_preserves_all_params():
    link = "tg://proxy?server=a.b.c&port=443&secret=ff&extra=true"
    result = tg_link_to_https(link)
    assert "server=a.b.c" in result
    assert "port=443" in result
    assert "secret=ff" in result
    assert "extra=true" in result
    assert result.startswith("https://t.me/proxy")


# ── generate_qr ───────────────────────────────────────────────────────────────


def test_generate_qr_returns_bytes():
    data = generate_qr("tg://proxy?server=1.2.3.4&port=443&secret=aabb")
    assert isinstance(data, bytes)
    assert len(data) > 0


def test_generate_qr_is_valid_png():
    data = generate_qr("https://t.me/proxy?server=1.2.3.4&port=443&secret=aabb")
    # PNG magic bytes: \x89PNG
    assert data[:4] == b"\x89PNG"


def test_generate_qr_different_inputs_differ():
    a = generate_qr("tg://proxy?server=1.1.1.1&port=443&secret=aa")
    b = generate_qr("tg://proxy?server=2.2.2.2&port=443&secret=bb")
    assert a != b


# ── format_bytes ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "octets, expected",
    [
        (0, "0.0 B"),
        (512, "512.0 B"),
        (1024, "1.0 KB"),
        (1_048_576, "1.0 MB"),
        (1_073_741_824, "1.0 GB"),
        (1_536_000, "1.5 MB"),
    ],
)
def test_format_bytes(octets: int, expected: str):
    assert format_bytes(octets) == expected
