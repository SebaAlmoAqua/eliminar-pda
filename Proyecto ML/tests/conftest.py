# -*- coding: utf-8 -*-
"""Pytest path bootstrap + shared fixtures for Proyecto ML."""
from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

import pytest

ML_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_ROOT.parent

if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

# reporte-stats lives in a hyphenated folder (not importable as a Python
# package); add it to sys.path so tests can `import reporte_stats` (the module
# file inside that dir) and `import normalize_op`.
RS_DIR = ML_ROOT / "reporte-stats"
if str(RS_DIR) not in sys.path:
    sys.path.insert(0, str(RS_DIR))


@pytest.fixture
def rs_module():
    """The reporte_stats module (imported from the reporte-stats/ dir)."""
    import reporte_stats as rs
    return rs


@pytest.fixture
def ml_root() -> Path:
    return ML_ROOT


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def sample_config_dict() -> dict[str, Any]:
    """Minimal config.yaml-shaped dict for offline RuntimeConfig builds."""
    return {
        "config_id": "test-cfg",
        "controller": {
            "batch_size": 5,
            "row_h": 32,
            "retries": 0,
            "confidence_floor": 0.0,
            "capture_enabled": True,
            "capture_required": True,
            "nav_mode": "y_offset",
            "row_index_mode": "anchor_is_row0",
        },
        "paths": {
            "wa": "Automatizar-sap/eliminacion-sap/WA.xlsx",
            "we": "Automatizar-sap/eliminacion-sap/WE.xlsx",
            "calibration": "Proyecto ML/configs/calibration.json",
            "captures": "Proyecto ML/captures",
            "logs": "Proyecto ML/logs",
        },
        "sap": {
            "title_must_contain": "Softproviding Core",
            "detail_title_substr": "Operación PDA",
            "go_to_list_frac": {"fx": 0.12, "fy": 0.50},
            "popup_keywords": ["confirm", "anular", "si", "warning", "aviso", "mensaje"],
        },
        "color_stub": {"mode": "pass_through"},
        "timing": {},
    }


@pytest.fixture
def sample_calibration_dict() -> dict[str, Any]:
    return {
        "calib_id": "test-cal",
        "frac_xy": {"fx": 0.5, "fy": 0.5},
        "go_to_list_frac": {"fx": 0.12, "fy": 0.50},
    }


@pytest.fixture
def null_driver():
    from bot.controller.actions import NullDriver

    return NullDriver()


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def make_solid_png(width: int = 64, height: int = 64, rgba: int = 200) -> bytes:
    """Valid RGB PNG large enough to pass min capture size gates."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend(
                (
                    (rgba + x) & 255,
                    (rgba + y) & 255,
                    (rgba + x + y) & 255,
                )
            )
    compressed = zlib.compress(bytes(raw), 1)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


@pytest.fixture
def solid_png_bytes() -> bytes:
    return make_solid_png(48, 48)


@pytest.fixture
def tmp_xlsx(tmp_path: Path):
    """Factory: write a minimal WA/WE-like workbook with PDA column."""

    def _make(name: str, ops: list, header: str = "PDA") -> Path:
        openpyxl = pytest.importorskip("openpyxl")
        path = tmp_path / name
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append([header, "note"])
        for op in ops:
            ws.append([op, "x"])
        wb.save(path)
        return path

    return _make


@pytest.fixture
def mini_runtime(tmp_path: Path, repo_root: Path, sample_calibration_dict: dict):
    """Build RuntimeConfig pointing at tmp captures/logs + calibration."""

    def _make(**ctrl_over) -> Any:
        from bot.run_void import RuntimeConfig

        cal_path = tmp_path / "cal.json"
        cal_path.write_text(json.dumps(sample_calibration_dict), encoding="utf-8")
        ctrl = {
            "batch_size": 5,
            "row_h": 32,
            "retries": 0,
            "confidence_floor": 0.0,
            "capture_enabled": True,
            "capture_required": True,
            "row_index_mode": "anchor_is_row0",
            **ctrl_over,
        }
        return RuntimeConfig(
            raw={"controller": ctrl, "sap": {}},
            repo_root=repo_root,
            ml_root=repo_root / "Proyecto ML",
            config_id="test-cfg",
            batch_size=int(ctrl["batch_size"]),
            row_h=int(ctrl["row_h"]),
            retries=int(ctrl["retries"]),
            confidence_floor=float(ctrl["confidence_floor"]),
            capture_enabled=bool(ctrl["capture_enabled"]),
            capture_required=bool(ctrl["capture_required"]),
            wa=tmp_path / "WA.xlsx",
            we=tmp_path / "WE.xlsx",
            calibration=cal_path,
            captures=tmp_path / "captures",
            logs=tmp_path / "logs",
            title_must_contain="Softproviding Core",
            detail_title_substr="Operación PDA",
            go_to_list_frac=(0.12, 0.50),
            color_mode="pass_through",
            timing={},
            popup_keywords=(
                "confirm",
                "anular",
                "si",
                "warning",
                "aviso",
                "mensaje",
            ),
            row_index_mode=str(ctrl.get("row_index_mode") or "anchor_is_row0"),
            color_learn_mode=False,  # disabled by default in tests
        )

    return _make
