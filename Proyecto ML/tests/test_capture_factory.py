# -*- coding: utf-8 -*-
"""RED/GREEN: capture PNG+JSON schema; required fail STOP; seeds RO."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.capture.factory import (
    META_REQUIRED_KEYS,
    CaptureError,
    CaptureFactory,
    is_seed_path,
)
from tests.conftest import make_solid_png


def test_write_png_and_sibling_json_schema(tmp_path, solid_png_bytes):
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="test_run",
        calib_id="c1",
        config_id="cfg1",
        enabled=True,
        required=True,
    )
    meta = fac.capture(
        "CLICK_ANULAR",
        op="123",
        confidence=0.9,
        status="ok",
        reason=None,
        window_title="Operación PDA 123",
        image_bytes=solid_png_bytes,
    )
    assert meta is not None
    png = tmp_path / "captures" / "test_run" / "0001_CLICK_ANULAR.png"
    js = tmp_path / "captures" / "test_run" / "0001_CLICK_ANULAR.json"
    assert png.is_file()
    assert js.is_file()
    data = json.loads(js.read_text(encoding="utf-8"))
    for k in META_REQUIRED_KEYS:
        assert k in data
    assert data["op"] == "123"
    assert data["fsm_state"] == "CLICK_ANULAR"
    assert data["calib_id"] == "c1"
    assert data["config_id"] == "cfg1"
    assert data["image_sha256"]
    assert "password" not in data


def test_capture_required_write_fail_raises(tmp_path, monkeypatch):
    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="fail_run",
        required=True,
        enabled=True,
    )

    def boom(_path: Path) -> None:
        raise OSError("disk full")

    fac._screenshot_fn = boom
    with pytest.raises(CaptureError):
        fac.capture("CLICK_ANULAR", op="1", status="ok")


def test_capture_disabled_returns_none(tmp_path):
    fac = CaptureFactory(tmp_path, enabled=False, required=True)
    assert fac.capture("X") is None


def test_seed_path_detection_and_refuse_write(tmp_path, solid_png_bytes):
    seed = tmp_path / "Automatizar-sap" / "eliminacion-sap" / "_eda_profile" / "iter"
    seed.mkdir(parents=True)
    assert is_seed_path(seed / "shot.png")

    fac = CaptureFactory(
        tmp_path / "captures",
        run_id="r",
        required=True,
        seed_roots=[seed],
        screenshot_fn=lambda p: Path(p).write_bytes(solid_png_bytes),
    )
    fac.capture("VERIFY_SCREEN", status="ok")
    fac.run_dir = seed
    with pytest.raises(CaptureError):
        fac.capture("CLICK_ANULAR", status="ok", image_bytes=make_solid_png())
