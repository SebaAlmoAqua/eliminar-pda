# -*- coding: utf-8 -*-
"""P0-1: map STOP reasons to process exit codes (pure function)."""
from __future__ import annotations

from bot.run_void import exit_code_for_summary


def test_exit_success_normal_end():
    assert exit_code_for_summary({"final_state": "BUSCAR_FILA", "reason": None}) == 0
    assert exit_code_for_summary({"final_state": "RE_ANCHOR_PAUSE", "reason": None}) == 0


def test_exit_no_detail_batch_end_is_zero():
    # batch finished with skips only — not a hard fail
    assert (
        exit_code_for_summary({"final_state": "STOP", "reason": "no_detail"}) == 0
    )


def test_exit_capture_fail_is_two():
    assert (
        exit_code_for_summary(
            {"final_state": "STOP", "reason": "capture_required_fail"}
        )
        == 2
    )


def test_exit_off_allowlist_and_title_mismatch_is_three():
    assert (
        exit_code_for_summary({"final_state": "STOP", "reason": "off_allowlist"}) == 3
    )
    assert (
        exit_code_for_summary({"final_state": "STOP", "reason": "title_mismatch"}) == 3
    )


def test_exit_abort_popup_focus_is_four():
    assert exit_code_for_summary({"final_state": "STOP", "reason": "abort"}) == 4
    assert (
        exit_code_for_summary({"final_state": "STOP", "reason": "unexpected_popup"})
        == 4
    )
    assert exit_code_for_summary({"final_state": "STOP", "reason": "no_sap_rect"}) == 4
    assert (
        exit_code_for_summary({"final_state": "STOP", "reason": "focus_lost"}) == 4
    )


def test_exit_unknown_stop_defaults_nonzero():
    code = exit_code_for_summary({"final_state": "STOP", "reason": "something_else"})
    assert code != 0
