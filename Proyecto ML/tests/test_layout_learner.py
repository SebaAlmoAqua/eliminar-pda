"""Tests for LayoutLearner (Module A) — A.1 through A.4."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.sap_window import Rect

# Module-level flag: skip if LayoutLearner not yet imported
pytest.importorskip("bot.layout_learner")

from bot.layout_learner import LayoutLearner, LayoutResult
from bot.run_void import VoidRunner
from bot.controller.allowlist import Allowlist
from bot.controller.actions import NullDriver


# ── A.1: Window detection ──────────────────────────────────────────────────────

class TestDetectWindow:
    """A.1 — SAP window detection at startup."""

    def test_detect_window_returns_rect(self):
        """mock rect_fn returns Rect → detect_window returns that rect."""
        learner = LayoutLearner(
            calib={},
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        rect = learner.detect_window()
        assert rect is not None
        assert rect.L == 960
        assert rect.T == 0
        assert rect.W == 960
        assert rect.H == 1080

    def test_detect_window_returns_none_when_not_found(self):
        """rect_fn returns None → detect_window returns None."""
        learner = LayoutLearner(
            calib={},
            config={},
            rect_fn=lambda: None,
        )
        assert learner.detect_window() is None


# ── A.2: Row detection + button validation ────────────────────────────────────

class TestDetectFirstRow:
    """A.2 — First PDA row Y position detection."""

    def test_detect_first_row_returns_anchor_y(self):
        """calibration has list_anchor_frac_xy → returns computed Y."""
        calib = {
            "list_row": {
                "list_anchor_frac_xy": {"fx": 0.1917, "fy": 0.5954},
            },
        }
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        anchor_y = learner.detect_first_row()
        # rect.T=0 + int(1080 * 0.5954) = 0 + int(643.032) = 643
        assert anchor_y == 643

    def test_detect_first_row_non_zero_rect_top(self):
        """rect with T=200 → Y computed from rect.T offset."""
        calib = {
            "list_row": {
                "list_anchor_frac_xy": {"fx": 0.1917, "fy": 0.5},
            },
        }
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(0, 200, 800, 600),
        )
        anchor_y = learner.detect_first_row()
        # 200 + int(600 * 0.5) = 200 + 300 = 500
        assert anchor_y == 500

    def test_detect_first_row_returns_none_when_no_calib(self):
        """no list_row in calib → returns None."""
        learner = LayoutLearner(
            calib={},
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        assert learner.detect_first_row() is None

    def test_detect_first_row_returns_none_when_no_window(self):
        """rect_fn returns None → detect_first_row returns None."""
        learner = LayoutLearner(
            calib={"list_row": {"list_anchor_frac_xy": {"fx": 0.1917, "fy": 0.5954}}},
            config={},
            rect_fn=lambda: None,
        )
        assert learner.detect_first_row() is None


class TestValidateButton:
    """A.2 — Button position validation."""

    def test_validate_button_returns_true_when_frac_exists(self):
        """fracixist for key → returns True."""
        calib = {"frac_xy": {"fx": 0.5573, "fy": 0.4176}}
        learner = LayoutLearner(calib=calib, config={})
        assert learner.validate_button("frac_xy") is True

    def test_validate_button_returns_false_when_frac_missing(self):
        """no frac for key → returns False."""
        learner = LayoutLearner(calib={}, config={})
        assert learner.validate_button("frac_xy") is False

    def test_validate_button_returns_false_when_partial_frac(self):
        """frac exists but missing fx → returns False."""
        calib = {"go_to_list_frac": {"fy": 0.5}}
        learner = LayoutLearner(calib=calib, config={})
        assert learner.validate_button("go_to_list_frac") is False

    def test_validate_button_returns_false_when_frac_not_dict(self):
        """frac value is a string → returns False (not a dict)."""
        calib = {"frac_xy": "not_a_dict"}
        learner = LayoutLearner(calib=calib, config={})
        assert learner.validate_button("frac_xy") is False


# ── A.3: Calibration fallback ────────────────────────────────────────────────

class TestCalibrateFallback:
    """A.3 / A.4 — calibrate() orchestrates detection with fallback."""

    def test_calibrate_updates_when_window_detected(self):
        """Window found → calibrate returns changed=True, fallback_used=False."""
        learner = LayoutLearner(
            calib={},
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        result = learner.calibrate()
        assert result.changed is True
        assert result.fallback_used is False
        assert result.calibration["sap_window"] == {"L": 960, "T": 0, "W": 960, "H": 1080}

    def test_calibrate_fallback_when_no_window(self):
        """No window found → fallback_used=True, calibration unchanged."""
        calib = {"calib_id": "test-cal", "frac_xy": {"fx": 0.5, "fy": 0.5}}
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: None,
        )
        result = learner.calibrate()
        assert result.fallback_used is True
        assert result.changed is False
        # calibration unchanged (no sap_window added)
        assert "sap_window" not in result.calibration
        assert result.calibration["calib_id"] == "test-cal"

    def test_calibrate_detects_changed_window_rect(self):
        """Window rect differs from existing → changed=True."""
        calib = {"sap_window": {"L": 0, "T": 0, "W": 800, "H": 600}}
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        result = learner.calibrate()
        assert result.changed is True
        assert result.calibration["sap_window"]["W"] == 960

    def test_calibrate_detects_changed_top_left(self):
        """Window L/T changed from existing → changed=True."""
        calib = {"sap_window": {"L": 0, "T": 0, "W": 960, "H": 1080}}
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(100, 50, 960, 1080),
        )
        result = learner.calibrate()
        assert result.changed is True
        assert result.calibration["sap_window"]["L"] == 100
        assert result.calibration["sap_window"]["T"] == 50

    def test_calibrate_updates_last_rect(self):
        """Window detected → last_rect updated in window_notes."""
        learner = LayoutLearner(
            calib={},
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        result = learner.calibrate()
        wn = result.calibration.get("window_notes", {})
        assert wn.get("last_rect") == {"L": 960, "T": 0, "W": 960, "H": 1080}

    def test_calibrate_no_change_when_rect_identical(self):
        """Window rect same as existing → changed=False."""
        calib = {"sap_window": {"L": 960, "T": 0, "W": 960, "H": 1080}}
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        result = learner.calibrate()
        assert result.changed is False
        assert result.fallback_used is False


# ── A.4: Save (persistence) ───────────────────────────────────────────────────

class TestSave:
    """A.4 — Calibration save does not overwrite with None."""

    def test_save_writes_full_calibration(self, tmp_path):
        """Save writes current calibration dict as JSON."""
        calib = {"calib_id": "test-cal", "frac_xy": {"fx": 0.5, "fy": 0.5}}
        learner = LayoutLearner(calib=calib, config={})
        path = tmp_path / "calibration.json"
        learner.save(path)
        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["calib_id"] == "test-cal"
        assert data["frac_xy"]["fx"] == 0.5

    def test_save_preserves_existing_values(self, tmp_path):
        """Existing keys in file are preserved; None values not written."""
        existing = {"calib_id": "original", "frac_xy": {"fx": 0.5, "fy": 0.5}}
        path = tmp_path / "calibration.json"
        path.write_text(json.dumps(existing), encoding="utf-8")

        # New calib has some keys but frac_xy intentionally None
        new_calib = {"calib_id": "updated", "frac_xy": None, "sap_window": {"L": 960, "T": 0, "W": 960, "H": 1080}}
        learner = LayoutLearner(calib=new_calib, config={})
        learner.save(path)

        data = json.loads(path.read_text(encoding="utf-8"))
        # frac_xy should NOT be in output (None values are excluded)
        assert "frac_xy" not in data or data["frac_xy"] is not None
        # calib_id updated
        assert data["calib_id"] == "updated"
        # sap_window added
        assert data["sap_window"]["L"] == 960

    def test_save_preserves_unknown_existing_keys(self, tmp_path):
        """Existing file has extra keys not in new calib → preserved."""
        existing = {"calib_id": "original", "legacy_key": "keep_me", "frac_xy": {"fx": 0.5, "fy": 0.5}}
        path = tmp_path / "calibration.json"
        path.write_text(json.dumps(existing), encoding="utf-8")

        new_calib = {"calib_id": "updated", "extra_info": "added"}
        learner = LayoutLearner(calib=new_calib, config={})
        learner.save(path)

        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["legacy_key"] == "keep_me"  # preserved from existing
        assert data["extra_info"] == "added"     # added from new calib
        assert data["frac_xy"]["fx"] == 0.5      # preserved from existing

    def test_save_empty_calib_preserves_existing(self, tmp_path):
        """Empty calib dict → existing file values preserved."""
        existing = {"calib_id": "original", "frac_xy": {"fx": 0.5, "fy": 0.5}}
        path = tmp_path / "calibration.json"
        path.write_text(json.dumps(existing), encoding="utf-8")

        learner = LayoutLearner(calib={}, config={})
        learner.save(path)

        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["calib_id"] == "original"
        assert data["frac_xy"]["fx"] == 0.5

    def test_save_creates_new_file_when_missing(self, tmp_path):
        """No existing file → save creates one."""
        calib = {"calib_id": "fresh"}
        learner = LayoutLearner(calib=calib, config={})
        path = tmp_path / "new_calibration.json"
        assert not path.exists()
        learner.save(path)
        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["calib_id"] == "fresh"


# ── A.4: Integration ──────────────────────────────────────────────────────────

class TestIntegration:
    """A.4 — LayoutLearner wiring into runner context."""

    def test_calibrate_then_save_produces_updated_file(self, tmp_path):
        """Full cycle: calibrate with window → save → file has sap_window."""
        calib = {"calib_id": "test-cal", "frac_xy": {"fx": 0.5, "fy": 0.5}}
        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        result = learner.calibrate()
        assert result.changed is True
        assert result.fallback_used is False

        path = tmp_path / "calibration.json"
        learner.save(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["sap_window"]["W"] == 960
        assert data["calib_id"] == "test-cal"
        assert data["frac_xy"]["fx"] == 0.5  # preserved

    def test_updated_calibration_passed_to_voidrunner(self, tmp_path, mini_runtime):
        """Updated calibration after calibrate() is used by VoidRunner."""
        rt = mini_runtime(batch_size=1)
        calib = {"calib_id": "runner-test", "frac_xy": {"fx": 0.5, "fy": 0.5}}

        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: Rect(960, 0, 960, 1080),
        )
        result = learner.calibrate()
        updated_calib = result.calibration

        # Pass updated calibration to VoidRunner
        runner = VoidRunner(
            rt,
            Allowlist(ops=["123456"]),
            updated_calib,
            driver=NullDriver(),
            title_fn=lambda: "Softproviding Core - list",
            rect_fn=lambda: Rect(0, 0, 960, 1080),
            max_rows=1,
            dry_run=True,
        )
        assert runner.calib is updated_calib
        assert runner.calib.get("sap_window", {}).get("W") == 960

    def test_fallback_calibration_used_when_no_window(self, tmp_path, mini_runtime, sample_calibration_dict):
        """No window detected → existing calibration passed through unchanged."""
        rt = mini_runtime(batch_size=1)
        calib = dict(sample_calibration_dict)

        learner = LayoutLearner(
            calib=calib,
            config={},
            rect_fn=lambda: None,  # no window
        )
        result = learner.calibrate()
        assert result.fallback_used is True
        assert result.calibration["calib_id"] == "test-cal"

        runner = VoidRunner(
            rt,
            Allowlist(ops=["123456"]),
            result.calibration,
            driver=NullDriver(),
            title_fn=lambda: "Softproviding Core - list",
            rect_fn=lambda: Rect(0, 0, 960, 1080),
            max_rows=1,
            dry_run=True,
        )
        assert runner.calib["calib_id"] == "test-cal"