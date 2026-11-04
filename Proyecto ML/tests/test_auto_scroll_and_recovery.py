"""Dedicated tests for auto-scroll and recovery features (T-006)."""

import pytest
from bot.run_void import VoidRunner
from bot.controller.actions import NullDriver, execute
from bot.controller.allowlist import Allowlist
from bot.sap_window import Rect


_DETAIL = "Operaci\u00f3n PDA 123456 - Softproviding Core"
_CONFIRM = "Confirmación - Softproviding Core"
_LIST = "Softproviding Core - list"


def _rect_fn() -> Rect:
    return Rect(L=0, T=0, W=960, H=1080)


def _always_detail(title: str = _DETAIL):
    return lambda: title


def _sequence(titles: list[str]):
    it = iter(titles)
    return lambda: next(it)


# ── Auto-scroll tests ──────────────────────────────────────────────────────


class TestAutoScroll:
    """Auto-scroll fires Page Down on RE_ANCHOR_PAUSE when enabled."""

    def test_scroll_triggers_page_down(
        self, mini_runtime, sample_calibration_dict
    ):
        """batch_size=2, max_rows=5 → 2 RE_ANCHOR_PAUSE triggers → 2 page_down."""
        rt = mini_runtime(
            batch_size=2,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        # Default: auto_scroll=True, scroll_max=5, recovery_enabled=False
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=5,
            dry_run=True,
            auto_reanchor=True,
        )
        result = runner.run()
        # Should have auto-scrolled (title_is_list_ok passes for _DETAIL)
        assert runner.scroll_count > 0, "Expected auto-scroll to fire"
        assert result["counts"]["voided"] == 5, f"voided={result['counts']}"
        assert result["final_state"] != "STOP"

    def test_scroll_max_limits_scrolls(
        self, mini_runtime, sample_calibration_dict
    ):
        """scroll_max=1 with batch_size=1 and max_rows=5 → only 1 page_down."""
        rt = mini_runtime(
            batch_size=1,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.scroll_max = 1  # only 1 auto-scroll allowed
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=5,
            dry_run=True,
            auto_reanchor=True,
        )
        result = runner.run()
        assert runner.scroll_count == 1, (
            f"Expected exactly 1 scroll, got {runner.scroll_count}"
        )
        # driver should have exactly 1 press_page_down call
        pg_calls = [
            c for c in runner.driver.calls if "press_page_down" in str(c[0])
        ]
        assert len(pg_calls) == 1, f"Expected 1 page_down, got {len(pg_calls)}"
        assert result["counts"]["voided"] == 5, f"voided={result['counts']}"
        assert result["final_state"] != "STOP"

    def test_scroll_disabled_when_auto_scroll_false(
        self, mini_runtime, sample_calibration_dict
    ):
        """auto_scroll=False → no page_down even on RE_ANCHOR_PAUSE."""
        rt = mini_runtime(
            batch_size=2,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.auto_scroll = False
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=5,
            dry_run=True,
            auto_reanchor=True,
        )
        result = runner.run()
        pg_calls = [
            c for c in runner.driver.calls if "press_page_down" in str(c[0])
        ]
        assert len(pg_calls) == 0, (
            f"Expected 0 page_down (disabled), got {len(pg_calls)}"
        )
        assert result["counts"]["voided"] == 5
        assert result["final_state"] != "STOP"


# ── Recovery tests ─────────────────────────────────────────────────────────


class TestRecovery:
    """Recovery skips non-voidable PDAs when recovery_enabled=True."""

    def test_recovery_skips_non_voidable(
        self, mini_runtime, sample_calibration_dict
    ):
        """Same title before/after anular click → non_voidable skip."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.recovery_enabled = True
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=1,
            dry_run=True,
        )
        result = runner.run()
        # With same title, recovery should skip (non_voidable)
        assert result["counts"]["skipped"] == 1, (
            f"Expected 1 skip (non_voidable), got {result['counts']}"
        )
        assert result["counts"]["voided"] == 0
        # Check audit for non_voidable reason
        non_voidable = [
            e for e in runner.audit.events
            if hasattr(e, "reason") and e.reason == "non_voidable"
        ]
        assert len(non_voidable) >= 1, "Expected at least 1 non_voidable audit event"

    def test_recovery_passes_on_different_title(
        self, mini_runtime, sample_calibration_dict
    ):
        """Different pre/post anular title → normal void flow."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.recovery_enabled = True
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        # Use a title that switches after 4 calls.
        # Call sequence with recovery: 1(514), 2(609), 3(627),
        #   4(pre_anular at 654), 5(post_anular at 665), 6+...
        # After call 4, switch to confirmation title to simulate popup
        counts = [0]

        def switching_title():
            counts[0] += 1
            return _DETAIL if counts[0] <= 5 else _CONFIRM

        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=switching_title,
            rect_fn=_rect_fn,
            max_rows=1,
            dry_run=True,
        )
        result = runner.run()
        # With different post title, recovery should NOT skip
        non_voidable = [
            e for e in runner.audit.events
            if hasattr(e, "reason") and e.reason == "non_voidable"
        ]
        assert len(non_voidable) == 0, (
            f"Expected 0 non_voidable, got {len(non_voidable)}"
        )
        # The row should have been voided or handled normally
        assert result["counts"]["voided"] == 1 or result["counts"]["skipped"] == 1

    def test_recovery_disabled_by_default(
        self, mini_runtime, sample_calibration_dict
    ):
        """recovery_enabled=False → recovery logic skipped even with same title."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        # recovery_enabled defaults to False
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=1,
            dry_run=True,
        )
        result = runner.run()
        # Without recovery, same title should NOT trigger non_voidable skip
        non_voidable = [
            e for e in runner.audit.events
            if hasattr(e, "reason") and e.reason == "non_voidable"
        ]
        assert len(non_voidable) == 0, (
            f"Expected 0 non_voidable (recovery disabled), got {len(non_voidable)}"
        )

    def test_recovery_skip_continues_to_next_row(
        self, mini_runtime, sample_calibration_dict
    ):
        """Recovery skip must NOT leave FSM stuck in CLICK_ANULAR.

        Regression test for bug where recovery skip skipped ANULAR_DONE
        and CONFIRM_DONE, leaving FSM in CLICK_ANULAR → next row's select
        raised ActionError → ABORT.
        """
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.recovery_enabled = True
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=3,
            dry_run=True,
        )
        result = runner.run()
        # All 3 rows should be skipped (non_voidable), not stopped
        assert result["counts"]["skipped"] == 3, (
            f"Expected 3 skips, got {result['counts']}"
        )
        assert result["counts"]["stopped"] == 0, "No stop expected"
        assert result["final_state"] != "STOP", (
            f"Expected non-STOP final state, got {result['final_state']}"
        )
        # Verify no action_error in audit (the bug symptom)
        action_errors = [
            e for e in runner.audit.events
            if hasattr(e, "event") and e.event == "action_error"
        ]
        assert len(action_errors) == 0, (
            f"Expected 0 action_errors, got {len(action_errors)}"
        )
