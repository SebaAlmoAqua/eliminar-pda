# -*- coding: utf-8 -*-
"""Phase C: Unit tests for png_dimensions() and assert_png_min_size().

RED → GREEN → REFACTOR: functions already exist; tests verify the contract.
"""
from __future__ import annotations

import pytest

from bot.capture.factory import (
    CaptureError,
    assert_png_min_size,
    png_dimensions,
)


class TestPngDimensions:
    """png_dimensions(data) → (w,h) or None."""

    def test_bad_header_returns_none(self) -> None:
        """Non-PNG bytes at the start return None."""
        assert png_dimensions(b"not a png file") is None

    def test_truncated_bytes_returns_none(self) -> None:
        """PNG signature but fewer than 24 total bytes returns None."""
        # 8-byte PNG signature but nothing else
        assert png_dimensions(b"\x89PNG\r\n\x1a\n" + b"short") is None
        # Exactly 24 bytes but no IHDR at position 12 — also None
        assert png_dimensions(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16) is None

    def test_missing_ihdr_returns_none(self) -> None:
        """Valid header length but IHDR tag missing returns None."""
        # 8 sig + 4 length + 4 tag (not IHDR) + 8 data = 24 bytes
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0d" + b"NOTI" + b"HDRxxxx"
        assert png_dimensions(data) is None

    def test_valid_png_returns_dimensions(self) -> None:
        """PNG with 64x64 resolution returns (64, 64)."""
        ihdr = b"\x00\x00\x00@\x00\x00\x00@\x08\x02\x00\x00\x00"  # 64x64
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        w, h = png_dimensions(data)
        assert w == 64
        assert h == 64

    def test_zero_size_dimensions(self) -> None:
        """PNG with 0x0 dimensions still returns (0, 0) — no filtering."""
        ihdr = b"\x00\x00\x00\x00\x00\x00\x00\x00\x08\x02\x00\x00\x00"  # 0x0
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        w, h = png_dimensions(data)
        assert w == 0
        assert h == 0


class TestAssertPngMinSize:
    """assert_png_min_size(data, ...) raises CaptureError when PNG is too small."""

    def test_too_few_bytes_raises(self) -> None:
        """Data shorter than min_bytes (64) raises CaptureError."""
        with pytest.raises(CaptureError, match="too small"):
            assert_png_min_size(b"\x89PNG\r\n\x1a\n" + b"short")

    def test_not_a_valid_png_raises(self) -> None:
        """Non-PNG data at or above min_bytes raises CaptureError."""
        with pytest.raises(CaptureError, match="not a valid PNG"):
            assert_png_min_size(b"A" * 64)

    def test_dimensions_below_min_raises_height(self) -> None:
        """Valid PNG but height below min_h (16) raises CaptureError."""
        # 10x5 PNG — width ok but height below 16
        ihdr = b"\x00\x00\x00\x0a\x00\x00\x00\x05\x08\x02\x00\x00\x00"
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        with pytest.raises(CaptureError, match="too small"):
            assert_png_min_size(data)

    def test_dimensions_below_min_raises_width(self) -> None:
        """Valid PNG but width below min_w (16) raises CaptureError."""
        ihdr = b"\x00\x00\x00\x05\x00\x00\x00\x14\x08\x02\x00\x00\x00"  # 5x20
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        with pytest.raises(CaptureError, match="too small"):
            assert_png_min_size(data, min_w=16, min_h=16)

    def test_exact_min_boundary_passes(self) -> None:
        """Valid PNG with exactly min_w=16, min_h=16 does NOT raise."""
        ihdr = b"\x00\x00\x00\x10\x00\x00\x00\x10\x08\x02\x00\x00\x00"  # 16x16
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        # Data must be >= min_bytes=64 — pad to 64
        data = data + b"\x00" * (64 - len(data))
        assert_png_min_size(data)

    def test_exact_min_bytes_boundary_passes(self) -> None:
        """Exactly min_bytes long with valid 16x16 dimensions passes."""
        ihdr = b"\x00\x00\x00\x10\x00\x00\x00\x10\x08\x02\x00\x00\x00"  # 16x16
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        # Pad to exactly 64 bytes (IHDR length field = 13, payload above is 33)
        data = data + b"\x00" * (64 - len(data))
        assert_png_min_size(data, min_bytes=64)

    def test_custom_min_dimensions_respected(self) -> None:
        """Custom min_w/min_h are checked instead of defaults."""
        ihdr = b"\x00\x00\x00\x20\x00\x00\x00\x05\x08\x02\x00\x00\x00"  # 32x5
        data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\r" + b"IHDR" + ihdr + b"...."
        data = data + b"\x00" * (64 - len(data))
        with pytest.raises(CaptureError, match="too small"):
            assert_png_min_size(data, min_w=16, min_h=16)
