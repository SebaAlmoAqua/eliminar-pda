"""Dedicated tests for color detection and red→green scroll (T-008)."""

import json
from pathlib import Path

import pytest
from bot.color_detect import (
    ColorProfile,
    ColorThresholds,
    is_row_green,
    is_row_red,
    sample_row_pixel,
)
from bot.run_void import VoidRunner
from bot.controller.actions import NullDriver
from bot.controller.allowlist import Allowlist
from bot.sap_window import Rect


_DETAIL = "Operaci\u00f3n PDA 123456 - Softproviding Core"


def _rect_fn() -> Rect:
    return Rect(L=0, T=0, W=960, H=1080)


def _always_detail(title: str = _DETAIL):
    return lambda: title


# ── Thresholds and classifiers ──────────────────────────────────────────────


class TestColorThresholds:
    def test_defaults(self):
        t = ColorThresholds()
        assert t.red_r_min == 150
        assert t.green_g_max == 100
        assert t.blue_b_max == 100
        assert t.green_g_min == 100
        assert t.red_r_max == 100

    def test_custom_values(self):
        t = ColorThresholds(red_r_min=200, green_g_min=120)
        assert t.red_r_min == 200
        assert t.green_g_min == 120


class TestRedDetection:
    @pytest.mark.parametrize(
        "rgb,expected",
        [
            ((180, 50, 40), True),   # clearly red
            ((200, 30, 20), True),   # very red
            ((151, 99, 99), True),   # borderline red
            ((100, 150, 100), False),  # clearly green
            ((150, 100, 100), False),  # exactly at threshold (not >)
            ((0, 0, 0), False),      # black
            ((255, 255, 255), False), # white
        ],
    )
    def test_is_row_red(self, rgb, expected):
        thresholds = ColorThresholds()
        assert is_row_red(rgb, thresholds) == expected


class TestGreenDetection:
    @pytest.mark.parametrize(
        "rgb,expected",
        [
            ((40, 160, 60), True),    # clearly green
            ((20, 200, 30), True),    # very green
            ((99, 101, 50), True),    # borderline green
            ((180, 50, 40), False),   # clearly red
            ((100, 100, 100), False), # exactly at threshold
        ],
    )
    def test_is_row_green(self, rgb, expected):
        thresholds = ColorThresholds()
        assert is_row_green(rgb, thresholds) == expected


class TestSampleRowPixel:
    def test_sample_with_mock_grab(self):
        """Verify pixel is sampled at correct fractional X and absolute Y."""
        rect = Rect(L=0, T=0, W=960, H=1080)
        x_frac = 0.5573
        y = 200

        # Mock PIL.Image: return pixel (100, 150, 200) at any position
        class MockImage:
            def getpixel(self, xy):
                return (100, 150, 200)

        def mock_grab(bbox):
            return MockImage()

        rgb = sample_row_pixel(rect, x_frac, y, grab_fn=mock_grab)
        assert rgb == (100, 150, 200)


# ── ColorProfile tests ──────────────────────────────────────────────────────


class TestColorProfile:
    def test_load_save_roundtrip(self, tmp_path):
        path = tmp_path / "profile.json"
        path.write_text(json.dumps({
            "red_samples": [[180, 50, 40]],
            "green_samples": [[40, 160, 60]],
            "learned_thresholds": None,
            "sample_count": 2,
            "updated_at": None,
        }))
        p = ColorProfile(path)
        assert len(p.red_samples) == 1
        assert len(p.green_samples) == 1
        assert p.sample_count == 2
        assert p.red_samples[0] == [180, 50, 40]

    def test_should_use_learned_requires_10_per_class(self, tmp_path):
        path = tmp_path / "profile.json"
        path.write_text("{}")
        p = ColorProfile(path)
        assert not p.should_use_learned()

        # 9 red, 10 green → not enough
        p.red_samples = [[180, 50, 40]] * 9
        p.green_samples = [[40, 160, 60]] * 10
        assert not p.should_use_learned()

        # 10 red, 10 green → enough
        p.red_samples.append([180, 50, 40])
        assert p.should_use_learned()

    def test_append_sample(self, tmp_path):
        path = tmp_path / "profile.json"
        p = ColorProfile(path)
        p.append_sample((180, 50, 40), "red")
        p.append_sample((40, 160, 60), "green")
        assert len(p.red_samples) == 1
        assert len(p.green_samples) == 1
        assert p.sample_count == 2

    def test_append_unknown_is_ignored(self, tmp_path):
        path = tmp_path / "profile.json"
        p = ColorProfile(path)
        p.append_sample((100, 100, 100), "unknown")
        assert len(p.red_samples) == 0
        assert len(p.green_samples) == 0
        assert p.sample_count == 0

    def test_compute_learned_thresholds(self, tmp_path):
        path = tmp_path / "profile.json"
        p = ColorProfile(path)
        # Red samples: high R, low G/B
        p.red_samples = [[180 + i, 50 + i * 2, 40 + i] for i in range(10)]
        # Green samples: low R, high G
        p.green_samples = [[40 + i, 160 + i * 2, 60 + i] for i in range(10)]
        t = p.compute_learned_thresholds()
        assert t.red_r_min > 0
        assert t.green_g_min > 0
        assert t.red_r_min > t.red_r_max  # red's R > green's R

    def test_compute_with_single_sample(self, tmp_path):
        """Even with 1 sample per class, compute works (no assertion on quality)."""
        path = tmp_path / "profile.json"
        p = ColorProfile(path)
        p.red_samples = [[180, 50, 40]]
        p.green_samples = [[40, 160, 60]]
        t = p.compute_learned_thresholds()
        assert isinstance(t, ColorThresholds)


# ── VoidRunner integration tests ────────────────────────────────────────────


class TestColorIntegration:
    """End-to-end: color check in run() loop."""

    def test_red_row_triggers_page_down(
        self, mini_runtime, sample_calibration_dict
    ):
        """Red pixel → skip + page_down, no void."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.color_detection_enabled = True
        rt.color_learn_mode = True
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])

        # Mock color_fn: always returns red
        def mock_color(x, y):
            return (200, 30, 20)

        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            color_fn=mock_color,
            max_rows=3,
            dry_run=True,
        )
        result = runner.run()
        # scroll_count stops at 5 (scroll_max), then normal flow voids 3 rows
        assert runner.scroll_count >= 1, "Expected at least 1 page_down"
        # Verify page_down was called at least once
        pg_calls = [
            c for c in runner.driver.calls if "press_page_down" in str(c[0])
        ]
        assert len(pg_calls) >= 1, f"Expected page_down, got {len(pg_calls)}"

    def test_green_row_proceeds_normally(
        self, mini_runtime, sample_calibration_dict
    ):
        """Green pixel → normal flow (select/dblclick/void)."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.color_detection_enabled = True
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])

        # Mock color_fn: always returns green
        def mock_color(x, y):
            return (40, 160, 60)

        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            color_fn=mock_color,
            max_rows=1,
            dry_run=True,
        )
        result = runner.run()
        # Green → should void normally
        assert result["counts"]["voided"] == 1, f"voided={result['counts']}"

    def test_color_detection_disabled_no_check(
        self, mini_runtime, sample_calibration_dict
    ):
        """color_detection_enabled=False → no color check, normal flow."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        # color_detection_enabled defaults to False
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])

        # Mock color_fn: returns red, but should be ignored
        def mock_color(x, y):
            return (200, 30, 20)

        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            color_fn=mock_color,
            max_rows=1,
            dry_run=True,
        )
        result = runner.run()
        # Color check disabled → normal void
        assert result["counts"]["voided"] == 1, f"voided={result['counts']}"
        red_skips = [
            e for e in runner.audit.events
            if hasattr(e, "reason") and e.reason == "red_row"
        ]
        assert len(red_skips) == 0

    def test_unknown_color_proceeds(
        self, mini_runtime, sample_calibration_dict
    ):
        """Not red nor green → proceed normally."""
        rt = mini_runtime(
            batch_size=5,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        rt.color_detection_enabled = True
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])

        # Mock color_fn: returns neutral (grey)
        def mock_color(x, y):
            return (128, 128, 128)

        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            color_fn=mock_color,
            max_rows=1,
            dry_run=True,
        )
        result = runner.run()
        # Unknown → should void normally
        assert result["counts"]["voided"] == 1, f"voided={result['counts']}"
