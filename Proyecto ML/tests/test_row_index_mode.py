# -*- coding: utf-8 -*-
"""P0-6: row Y computation for anchor_is_row0 vs legacy_skip_anchor."""
from __future__ import annotations

from bot.run_void import row_target_y


def test_anchor_is_row0_y():
    # mouse on first row to void → row 0 at anchor
    assert row_target_y(anchor_y=200, row_index=0, row_h=32, mode="anchor_is_row0") == 200
    assert row_target_y(anchor_y=200, row_index=1, row_h=32, mode="anchor_is_row0") == 232
    assert row_target_y(anchor_y=200, row_index=2, row_h=32, mode="anchor_is_row0") == 264


def test_legacy_skip_anchor_y():
    # deploy heritage: first void at anchor + 1*row_h
    assert (
        row_target_y(anchor_y=200, row_index=0, row_h=32, mode="legacy_skip_anchor")
        == 232
    )
    assert (
        row_target_y(anchor_y=200, row_index=1, row_h=32, mode="legacy_skip_anchor")
        == 264
    )


def test_default_mode_is_anchor_is_row0():
    assert row_target_y(anchor_y=100, row_index=0, row_h=40) == 100


def test_unknown_mode_raises():
    import pytest

    with pytest.raises(ValueError):
        row_target_y(100, 0, 32, mode="nope")
