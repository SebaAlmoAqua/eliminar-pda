# -*- coding: utf-8 -*-
"""Phase C: Unit tests for Rect.from_dict().

RED → GREEN → REFACTOR: Rect already exists; tests verify from_dict contract.
"""
from __future__ import annotations

import pytest

from bot.sap_window import Rect


class TestRectFromDict:
    """Rect.from_dict(d) → Rect, with type coercion."""

    def test_all_keys_present(self) -> None:
        r = Rect.from_dict({"L": 10, "T": 20, "W": 800, "H": 600})
        assert r == Rect(L=10, T=20, W=800, H=600)

    def test_missing_key_raises_key_error(self) -> None:
        with pytest.raises(KeyError):
            Rect.from_dict({"L": 10, "T": 20, "W": 800})

    def test_extra_keys_ignored(self) -> None:
        r = Rect.from_dict({"L": 1, "T": 2, "W": 3, "H": 4, "extra": "ignored"})
        assert r == Rect(L=1, T=2, W=3, H=4)

    def test_zero_values_accepted(self) -> None:
        r = Rect.from_dict({"L": 0, "T": 0, "W": 0, "H": 0})
        assert r == Rect(L=0, T=0, W=0, H=0)

    def test_negative_values_accepted(self) -> None:
        r = Rect.from_dict({"L": -10, "T": -20, "W": -1, "H": -5})
        assert r == Rect(L=-10, T=-20, W=-1, H=-5)

    def test_float_values_coerced_to_int(self) -> None:
        r = Rect.from_dict({"L": 10.7, "T": 20.3, "W": 800.9, "H": 600.1})
        assert r == Rect(L=10, T=20, W=800, H=600)

    def test_string_numeric_values_coerced(self) -> None:
        r = Rect.from_dict({"L": "50", "T": "100", "W": "1024", "H": "768"})
        assert r == Rect(L=50, T=100, W=1024, H=768)

    def test_integer_string_values(self) -> None:
        """String integer values are coerced via int()."""
        r = Rect.from_dict({"L": "50", "T": "100", "W": "1024", "H": "768"})
        assert r == Rect(L=50, T=100, W=1024, H=768)

    def test_negative_integer_string(self) -> None:
        """Negative integer strings are coerced."""
        r = Rect.from_dict({"L": "-10", "T": "-5", "W": "-1", "H": "0"})
        assert r == Rect(L=-10, T=-5, W=-1, H=0)
