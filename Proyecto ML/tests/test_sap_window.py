# -*- coding: utf-8 -*-
"""Contract tests: title gates + frac math (offline)."""
from __future__ import annotations

import pytest

from bot.sap_window import (
    Rect,
    frac_to_screen,
    parse_op_from_title,
    title_is_detail,
    title_is_list_ok,
    title_matches,
)


def test_frac_to_screen_basic():
    r = Rect(L=960, T=0, W=960, H=1080)
    x, y = frac_to_screen(r, 0.5573, 0.4176)
    assert x == 960 + int(960 * 0.5573)
    assert y == 0 + int(1080 * 0.4176)


def test_frac_to_screen_dict_and_invalid():
    x, y = frac_to_screen({"L": 0, "T": 0, "W": 100, "H": 100}, 0.5, 0.25)
    assert (x, y) == (50, 25)
    with pytest.raises(ValueError):
        frac_to_screen(Rect(0, 0, 0, 10), 0.1, 0.1)


def test_parse_op_from_title():
    assert parse_op_from_title("Softproviding Core - Operación PDA 2786509475") == "2786509475"
    assert parse_op_from_title("PDA 123") == "123"
    assert parse_op_from_title("no op here") is None
    assert parse_op_from_title(None) is None


def test_title_gates():
    assert title_is_list_ok("Softproviding Core - Cockpit")
    assert not title_is_list_ok("Notepad")
    assert title_matches("ABC Softproviding Core XYZ", "Softproviding Core")
    assert title_is_detail("Softproviding - Operación PDA 1")
    assert title_is_detail("Softproviding - Operacion PDA 1")  # no accent
    assert not title_is_detail("Softproviding Core list only")
