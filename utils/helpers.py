"""Utility helpers: QR-code generation and proxy link transformation."""

from __future__ import annotations

import io
from urllib.parse import urlparse, urlunparse

import qrcode
from qrcode.image.pil import PilImage


def generate_qr(link: str) -> bytes:
    """Render *link* as a PNG QR-code and return raw bytes."""
    qr: qrcode.QRCode[PilImage] = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(link)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def tg_link_to_https(tg_link: str) -> str:
    """Convert ``tg://proxy?...`` to ``https://t.me/proxy?...``.

    Uses :mod:`urllib.parse` for reliable parsing — query parameters are
    preserved verbatim without re-encoding.

    >>> tg_link_to_https("tg://proxy?server=1.2.3.4&port=443&secret=abc")
    'https://t.me/proxy?server=1.2.3.4&port=443&secret=abc'
    """
    parsed = urlparse(tg_link)
    return urlunparse(
        (
            "https",           # scheme
            "t.me",            # netloc
            "/proxy",          # path  (host part of tg:// becomes path)
            parsed.params,
            parsed.query,
            parsed.fragment,
        )
    )


def format_bytes(octets: int) -> str:
    """Human-readable traffic size."""
    value = float(octets)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} PB"
