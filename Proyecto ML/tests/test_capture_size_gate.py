# -*- coding: utf-8 -*-
"""P0-2: reject absurdly small PNG when capture_required; accept real-ish bytes."""
from __future__ import annotations

from pathlib import Path

import pytest

from bot.capture.factory import CaptureError, CaptureFactory
from tests.conftest import make_solid_png

# 1x1 transparent PNG (same as legacy placeholder)
_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_required_rejects_1x1_placeholder_bytes(tmp_path):
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="tiny",
        required=True,
        enabled=True,
    )
    with pytest.raises(CaptureError, match="too small|min"):
        fac.capture("CLICK_ANULAR", op="1", status="ok", image_bytes=_TINY_PNG)


def test_required_accepts_solid_png_above_min(tmp_path, solid_png_bytes):
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="ok",
        required=True,
        enabled=True,
    )
    meta = fac.capture(
        "CLICK_ANULAR",
        op="1",
        status="ok",
        image_bytes=solid_png_bytes,
    )
    assert meta is not None
    assert meta.image_sha256


def test_screenshot_fn_writing_larger_png_passes(tmp_path, solid_png_bytes):
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="shot",
        required=True,
        enabled=True,
        screenshot_fn=lambda p: Path(p).write_bytes(solid_png_bytes),
    )
    meta = fac.capture("VERIFY_SCREEN", status="ok")
    assert meta is not None


def test_required_default_backend_without_fn_fails_closed(tmp_path):
    """No screenshot_fn and no image_bytes must not silently accept 1x1."""
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="nofn",
        required=True,
        enabled=True,
        screenshot_fn=None,
    )
    with pytest.raises(CaptureError):
        fac.capture("CLICK_ANULAR", op="1", status="ok")


def test_optional_capture_may_skip_tiny(tmp_path):
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="opt",
        required=False,
        enabled=True,
    )
    # soft: return None rather than raise when tiny
    result = fac.capture("LOG", status="ok", image_bytes=_TINY_PNG)
    assert result is None
