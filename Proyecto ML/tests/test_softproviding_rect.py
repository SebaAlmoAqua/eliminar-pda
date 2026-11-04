# -*- coding: utf-8 -*-
"""P0-5: Softproviding rect only when title matches must_contain."""
from __future__ import annotations

import pytest

from bot.sap_window import Rect, get_softproviding_rect


def test_rect_none_when_title_mismatch():
    rect = get_softproviding_rect(
        title="Notepad - untitled",
        must_contain="Softproviding Core",
        rect_fn=lambda: Rect(0, 0, 800, 600),
    )
    assert rect is None


def test_rect_returned_when_title_ok():
    expected = Rect(10, 20, 900, 700)
    rect = get_softproviding_rect(
        title="Softproviding Core - list",
        must_contain="Softproviding Core",
        rect_fn=lambda: expected,
    )
    assert rect == expected


def test_rect_none_when_rect_fn_returns_none():
    rect = get_softproviding_rect(
        title="Softproviding Core",
        must_contain="Softproviding Core",
        rect_fn=lambda: None,
    )
    assert rect is None


def test_void_runner_stops_on_focus_lost_before_anular(mini_runtime, null_driver):
    import json

    from bot.controller.allowlist import Allowlist
    from bot.controller.fsm import State
    from bot.run_void import VoidRunner
    from tests.conftest import make_solid_png

    rt = mini_runtime()
    n = {"i": 0}

    def title_fn():
        n["i"] += 1
        if n["i"] == 1:
            return "Softproviding Core - list"
        return "Softproviding Core - Operación PDA 111"

    def rect_fn():
        # After detail, focus "lost" → wrong title path via bound helper
        if n["i"] <= 1:
            return Rect(0, 0, 1000, 1000)
        return None

    runner = VoidRunner(
        rt,
        Allowlist(["111"]),
        json.loads(rt.calibration.read_text(encoding="utf-8")),
        driver=null_driver,
        title_fn=title_fn,
        rect_fn=rect_fn,
        anchor=(10, 20),
        dry_run=True,
        max_rows=1,
        auto_reanchor=True,
    )
    solid = make_solid_png()
    runner.factory._screenshot_fn = lambda p: p.write_bytes(solid)
    summary = runner.run()
    # dry_run historically faked rect; now focus/rect gate should STOP
    assert summary["final_state"] == State.STOP.value
    assert summary["reason"] in {"no_sap_rect", "focus_lost"}
    assert summary["counts"]["voided"] == 0
