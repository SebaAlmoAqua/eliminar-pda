# -*- coding: utf-8 -*-
"""P1-1: Excel scientific float ops must not collapse to '2'."""
from __future__ import annotations

from bot.controller.allowlist import normalize_op


def test_scientific_float_value():
    # Excel often stores large PDA ids as float
    assert normalize_op(2.786509475e9) == "2786509475"
    assert normalize_op(2786509475.0) == "2786509475"


def test_scientific_string_from_csv_export():
    assert normalize_op("2.786509475e9") == "2786509475"
    assert normalize_op("2.786509475E+09") == "2786509475"


def test_normal_digit_string_unchanged():
    assert normalize_op("2786509475") == "2786509475"
    assert normalize_op("123.0") == "123"
