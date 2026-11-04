# -*- coding: utf-8 -*-
"""P0-3: unexpected popup/title keywords STOP without Anular."""
from __future__ import annotations

import json

from bot.controller.actions import NullDriver
from bot.controller.allowlist import Allowlist
from bot.controller.fsm import State
from bot.run_void import VoidRunner
from bot.sap_window import Rect


def test_popup_keyword_before_anular_stops_without_click(mini_runtime):
    rt = mini_runtime()
    n = {"i": 0}

    def title_fn():
        n["i"] += 1
        if n["i"] == 1:
            return "Softproviding Core - list"
        # detail opens then unexpected modal text in title
        if n["i"] == 2:
            return "Softproviding Core - Operación PDA 111"
        return "SAP Warning - Mensaje de sistema"

    driver = NullDriver()
    runner = VoidRunner(
        rt,
        Allowlist(["111"]),
        json.loads(rt.calibration.read_text(encoding="utf-8")),
        driver=driver,
        title_fn=title_fn,
        rect_fn=lambda: Rect(0, 0, 1000, 1000),
        anchor=(10, 20),
        dry_run=True,
        max_rows=1,
        auto_reanchor=True,
    )
    # inject solid capture so capture gate is not the stop reason
    from tests.conftest import make_solid_png

    solid = make_solid_png()
    runner.factory._screenshot_fn = lambda p: p.write_bytes(solid)

    summary = runner.run()
    assert summary["final_state"] == State.STOP.value
    assert summary["reason"] == "unexpected_popup"
    anular_calls = [c for c in driver.calls if c[0] == "click" and len(c) >= 3]
    # Anular uses move_to + click at frac center; ensure no anular action recorded
    # NullDriver records click for anular — count clicks after list open
    assert not any(
        e.event == "voided" for e in runner.audit.events
    )
    # safer: no voided count
    assert summary["counts"]["voided"] == 0


def test_title_looks_like_popup_helper():
    from bot.run_void import title_looks_like_unexpected_popup

    kws = ("warning", "aviso", "mensaje", "confirm")
    assert title_looks_like_unexpected_popup("SAP Warning dialog", kws)
    assert title_looks_like_unexpected_popup("Aviso del sistema", kws)
    assert not title_looks_like_unexpected_popup(
        "Softproviding Core - Operación PDA 111", kws
    )
    assert not title_looks_like_unexpected_popup("Softproviding Core - list", kws)
