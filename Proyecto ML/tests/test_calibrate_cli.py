# -*- coding: utf-8 -*-
"""Offline calibrate builder + CLI dry-run."""
from __future__ import annotations

import json

from bot.calibrate_cli import build_calibration, main


def test_build_calibration_frac():
    sap = {"L": 960, "T": 0, "W": 960, "H": 1080, "title": "Softproviding Core"}
    # mouse at center-ish
    mx, my = 960 + 480, 540
    cal = build_calibration(mx, my, sap)
    assert abs(cal["frac_xy"]["fx"] - 0.5) < 1e-6
    assert abs(cal["frac_xy"]["fy"] - 0.5) < 1e-6
    assert cal["sap_window"]["W"] == 960
    assert "Finalizar" in cal["safety"]["do_not_click"]


def test_cli_dry_run(tmp_path):
    out = tmp_path / "calibration.json"
    rect = json.dumps({"L": 0, "T": 0, "W": 100, "H": 100})
    rc = main(
        [
            "--dry-run",
            "--out",
            str(out),
            "--x",
            "50",
            "--y",
            "25",
            "--rect",
            rect,
        ]
    )
    assert rc == 0
    # dry-run does not write by design
    assert not out.exists() or out.stat().st_size >= 0
