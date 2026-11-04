# -*- coding: utf-8 -*-
"""RED tests for TimingProfile (Module C) — C.1 through C.4."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("bot.timing_profile")

from bot.controller.actions import NullDriver
from bot.sap_window import Rect
from bot.timing_profile import TimingProfile


# ── C.1: Record + P50/P90 ─────────────────────────────────────────────────────


class TestRecordAndPercentiles:
    """C.1 — Record timing samples and compute P50/P90 correctly."""

    def test_record_appends_samples(self):
        """record() stores samples per operation."""
        tp = TimingProfile()
        tp.record("select", 0.3)
        tp.record("select", 0.5)
        tp.record("select", 0.7)
        summary = tp.summary
        assert "select" in summary
        assert summary["select"]["count"] == 3

    def test_p50_p90_computed_correctly(self):
        """P50 and P90 computed from recorded samples."""
        tp = TimingProfile()
        # 5 samples: [0.1, 0.3, 0.5, 0.7, 0.9]
        for v in [0.1, 0.3, 0.5, 0.7, 0.9]:
            tp.record("dblclick", v)
        summary = tp.summary["dblclick"]
        # P50 = median = 0.5
        assert summary["p50"] == 0.5
        # P90 = 90th percentile ≈ 0.9
        assert summary["p90"] == 0.9

    def test_p50_p90_with_even_sample_count(self):
        """P50/P90 computed correctly with 6 samples."""
        tp = TimingProfile()
        # 6 samples: [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        for v in [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]:
            tp.record("anular", v)
        summary = tp.summary["anular"]
        # P50 = sorted[3] = 4.0 (int(6 * 0.5) = 3)
        assert summary["p50"] == 4.0
        # P90 = sorted[5] = 6.0 (int(6 * 0.9) = 5)
        assert summary["p90"] == 6.0

    def test_get_wait_returns_p50(self):
        """get_wait() returns P50 (not P90) for a normal operation."""
        tp = TimingProfile()
        for v in [0.2, 0.4, 0.6, 0.8, 1.0]:
            tp.record("select", v)
        # P50 = 0.6
        assert tp.get_wait("select") == 0.6

    def test_multiple_operations_independent(self):
        """Samples for different operations are stored independently."""
        tp = TimingProfile()
        tp.record("select", 0.3)
        tp.record("dblclick", 1.5)
        assert tp.get_wait("select") == 0.3
        assert tp.get_wait("dblclick") == 1.5


# ── C.3: Clamping within bounds ──────────────────────────────────────────────


class TestClamping:
    """C.3 — Learned waits clamped between min and max bounds."""

    def test_clamp_above_max(self):
        """P50 above max_bound → clamped to max_bound."""
        tp = TimingProfile(config={"min_wait_s": 0.1, "max_wait_s": 3.0})
        for v in [4.0, 5.0, 6.0]:
            tp.record("select", v)
        # P50 = 5.0 > max=3.0 → clamped to 3.0
        assert tp.get_wait("select") == 3.0

    def test_clamp_below_min(self):
        """P50 below min_bound → clamped to min_bound."""
        tp = TimingProfile(config={"min_wait_s": 0.3, "max_wait_s": 5.0})
        for v in [0.01, 0.02, 0.03]:
            tp.record("select", v)
        # P50 = 0.02 < min=0.3 → clamped to 0.3
        assert tp.get_wait("select") == 0.3

    def test_within_bounds_unchanged(self):
        """P50 within bounds → returned as-is."""
        tp = TimingProfile(config={"min_wait_s": 0.1, "max_wait_s": 5.0})
        tp.record("enter", 1.0)
        assert tp.get_wait("enter") == 1.0

    def test_apply_to_clamps_all_values(self):
        """apply_to() clamps all timing values within bounds."""
        tp = TimingProfile(config={"min_wait_s": 0.3, "max_wait_s": 3.0})
        tp.record("select", 5.0)
        tp.record("dblclick", 0.01)
        result = tp.apply_to({"after_select_s": 0.3, "after_dblclick_s": 1.2})
        assert result["after_select_s"] == 3.0  # clamped down
        assert result["after_dblclick_s"] == 0.3  # clamped up


# ── C.2: Persistence — Load ──────────────────────────────────────────────────


class TestLoad:
    """C.2 — Load timing data from JSON file."""

    def test_load_existing_file(self, tmp_path):
        """Load from valid JSON file restores samples."""
        path = tmp_path / "timing_profile.json"
        data = {
            "samples": {
                "select": [0.3, 0.5, 0.7],
                "dblclick": [1.0, 1.5, 2.0],
            }
        }
        path.write_text(json.dumps(data), encoding="utf-8")
        tp = TimingProfile(path=path)
        assert tp.get_wait("select") == 0.5  # P50 of [0.3, 0.5, 0.7]
        assert tp.get_wait("dblclick") == 1.5  # P50 of [1.0, 1.5, 2.0]

    def test_load_missing_file_uses_defaults(self):
        """Missing file → no crash, returns default wait."""
        tp = TimingProfile(path=Path("/nonexistent/timing_profile.json"))
        assert tp.get_wait("select") == 0.5  # default

    def test_load_corrupted_file_uses_defaults(self, tmp_path):
        """Corrupted JSON → no crash, returns default wait."""
        path = tmp_path / "bad.json"
        path.write_text("{bad json", encoding="utf-8")
        tp = TimingProfile(path=path)
        assert tp.get_wait("select") == 0.5  # default

    def test_load_roundtrip_preserves_percentiles(self, tmp_path):
        """Save → Load → P50/P90 unchanged."""
        path = tmp_path / "roundtrip.json"
        tp1 = TimingProfile(path=path)
        for v in [0.1, 0.2, 0.3, 0.4, 0.5]:
            tp1.record("go_to_list", v)
        tp1.save(path)

        tp2 = TimingProfile(path=path)
        s = tp2.summary["go_to_list"]
        assert s["p50"] == 0.3
        assert s["p90"] == 0.5
        assert s["count"] == 5


# ── C.2: Persistence — Save (atomic) ─────────────────────────────────────────


class TestSave:
    """C.2 — Save timing data with atomic write."""

    def test_save_creates_file(self, tmp_path):
        """Save writes timing data to JSON file."""
        path = tmp_path / "timing_profile.json"
        tp = TimingProfile()
        tp.record("select", 0.5)
        tp.save(path)
        assert path.exists()

    def test_save_contains_samples_and_summary(self, tmp_path):
        """Saved file contains samples dict and summary."""
        path = tmp_path / "out.json"
        tp = TimingProfile()
        tp.record("anular", 2.0)
        tp.save(path)
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert "samples" in raw
        assert "summary" in raw
        assert raw["samples"]["anular"] == [2.0]

    def test_save_atomic_temp_file_removed(self, tmp_path):
        """Temp .tmp file does not remain after save."""
        path = tmp_path / "atomic.json"
        tp = TimingProfile()
        tp.record("select", 0.5)
        tp.save(path)
        assert not path.with_suffix(".tmp").exists()
        assert path.exists()

    def test_save_preserves_existing_file_if_overwrite(self, tmp_path):
        """Save overwrites existing file with new data."""
        path = tmp_path / "overwrite.json"
        path.write_text(json.dumps({"samples": {"select": [0.1]}}), encoding="utf-8")

        tp = TimingProfile(path=path)
        tp.record("dblclick", 1.5)
        tp.save(path)

        raw = json.loads(path.read_text(encoding="utf-8"))
        # New data replaces old
        assert "dblclick" in raw["samples"]
        assert raw["samples"]["dblclick"] == [1.5]


# ── Empty profile ────────────────────────────────────────────────────────────


class TestEmptyProfile:
    """Empty profile returns default wait."""

    def test_empty_profile_returns_default(self):
        """No samples recorded → returns default wait."""
        tp = TimingProfile()
        assert tp.get_wait("select") == 0.5

    def test_empty_profile_custom_default(self):
        """Custom default_wait config used when no samples."""
        tp = TimingProfile(config={"default_wait": 1.0})
        assert tp.get_wait("select") == 1.0

    def test_empty_summary_is_empty(self):
        """No samples → summary is empty dict."""
        tp = TimingProfile()
        assert tp.summary == {}

    def test_record_unknown_operation_does_not_crash(self):
        """Recording an unlisted operation name is tolerated."""
        tp = TimingProfile()
        tp.record("nonexistent", 1.0)  # should not raise


# ── Integration: apply_to replaces timing dict ───────────────────────────────


class TestApplyTo:
    """C.4 — apply_to() modifies timing dict with learned values."""

    def test_apply_to_overrides_known_operations(self):
        """apply_to() replaces config timing keys with learned P50 values."""
        tp = TimingProfile()
        tp.record("select", 0.8)
        tp.record("dblclick", 2.0)
        result = tp.apply_to({
            "after_select_s": 0.3,
            "after_dblclick_s": 1.2,
            "after_anular_s": 2.5,
        })
        assert result["after_select_s"] == 0.8  # overridden by learned P50
        assert result["after_dblclick_s"] == 2.0  # overridden by learned P50
        assert result["after_anular_s"] == 2.5  # unchanged (no samples)

    def test_apply_to_preserves_unknown_keys(self):
        """apply_to() preserves keys not in known operation map."""
        tp = TimingProfile()
        result = tp.apply_to({"custom_key": 1.0})
        assert result["custom_key"] == 1.0

    def test_apply_to_with_no_samples_leaves_unchanged(self):
        """No samples for any operation → timing dict unchanged."""
        tp = TimingProfile()
        original = {"after_select_s": 0.3, "after_dblclick_s": 1.2}
        result = tp.apply_to(dict(original))
        assert result == original

    def test_apply_to_all_operations_mapped(self):
        """All 5 operations in OPERATION_KEYS are applied (within max bound)."""
        tp = TimingProfile(config={"max_wait_s": 10.0})
        for op in ["select", "dblclick", "anular", "enter", "go_to_list"]:
            tp.record(op, 3.0)
        result = tp.apply_to({
            "after_select_s": 0.3,
            "after_dblclick_s": 1.2,
            "after_anular_s": 2.5,
            "after_enter_s": 1.0,
            "after_go_to_list_s": 0.5,
        })
        assert all(v == 3.0 for v in result.values())


# ── Integration: VoidRunner _sleep records timing ───────────────────────────


class TestVoidRunnerIntegration:
    """C.4 — TimingProfile integrated with VoidRunner."""

    def test_sleep_records_timing_with_profile(self, tmp_path):
        """VoidRunner._sleep() records elapsed time to TimingProfile."""
        from bot.run_void import RuntimeConfig, VoidRunner
        from bot.controller.allowlist import Allowlist

        # Build minimal RuntimeConfig with timing value
        rt = RuntimeConfig(
            raw={},
            repo_root=Path.cwd().parent,
            ml_root=Path.cwd(),
            config_id="test",
            batch_size=1,
            row_h=32,
            retries=0,
            confidence_floor=0.0,
            capture_enabled=False,
            capture_required=False,
            wa=tmp_path / "WA.xlsx",
            we=tmp_path / "WE.xlsx",
            calibration=tmp_path / "cal.json",
            captures=tmp_path / "captures",
            logs=tmp_path / "logs",
            title_must_contain="test",
            detail_title_substr="test",
            go_to_list_frac=(0.5, 0.5),
            color_mode="pass_through",
            timing={"after_select_s": 0.01},
            color_detection_enabled=False,
            color_profile_path=tmp_path / "color_profile.json",
            adaptive_timing_enabled=False,
            timing_profile_path=tmp_path / "timing_profile.json",
        )

        tp = TimingProfile(config={"min_wait_s": 0.001, "max_wait_s": 1.0})
        runner = VoidRunner(
            rt,
            Allowlist(ops=["123"]),
            {},
            driver=NullDriver(),
            title_fn=lambda: "test",
            rect_fn=lambda: Rect(0, 0, 100, 100),
            dry_run=False,  # must be False so _sleep actually sleeps + records
            color_profile=None,
            timing_profile=tp,
        )
        runner._sleep("after_select_s", 0.01)
        runner._sleep("after_select_s", 0.01)

        summary = tp.summary
        assert "select" in summary
        assert summary["select"]["count"] == 2
        # Each call slept ~0.01s
        assert summary["select"]["min"] >= 0.0

    def test_sleep_does_not_record_in_dry_run(self, tmp_path):
        """Dry-run mode skips both sleep and recording."""
        from bot.run_void import RuntimeConfig, VoidRunner
        from bot.controller.allowlist import Allowlist

        rt = RuntimeConfig(
            raw={},
            repo_root=Path.cwd().parent,
            ml_root=Path.cwd(),
            config_id="test",
            batch_size=1,
            row_h=32,
            retries=0,
            confidence_floor=0.0,
            capture_enabled=False,
            capture_required=False,
            wa=tmp_path / "WA.xlsx",
            we=tmp_path / "WE.xlsx",
            calibration=tmp_path / "cal.json",
            captures=tmp_path / "captures",
            logs=tmp_path / "logs",
            title_must_contain="test",
            detail_title_substr="test",
            go_to_list_frac=(0.5, 0.5),
            color_mode="pass_through",
            timing={"after_select_s": 1.0},
            color_detection_enabled=False,
            color_profile_path=tmp_path / "color_profile.json",
            adaptive_timing_enabled=False,
            timing_profile_path=tmp_path / "timing_profile.json",
        )

        tp = TimingProfile()
        runner = VoidRunner(
            rt,
            Allowlist(ops=["123"]),
            {},
            driver=NullDriver(),
            title_fn=lambda: "test",
            rect_fn=lambda: Rect(0, 0, 100, 100),
            dry_run=True,  # dry-run → no recording
            color_profile=None,
            timing_profile=tp,
        )
        runner._sleep("after_select_s", 1.0)

        assert tp.summary == {}

    def test_apply_to_used_in_main(self, tmp_path):
        """TimingProfile.apply_to() modifies rt.timing when enabled."""
        from bot.run_void import load_runtime_config

        # Write a config YAML with adaptive_timing enabled
        cfg_path = tmp_path / "test_config.yaml"
        profile_path = (tmp_path / "timing_profile.json").as_posix()
        cfg_path.write_text(
            "config_id: test\n"
            "controller:\n"
            "  batch_size: 1\n"
            "  row_h: 32\n"
            "  retries: 0\n"
            "  confidence_floor: 0.0\n"
            "  capture_enabled: false\n"
            "  capture_required: false\n"
            "paths:\n"
            "  wa: WA.xlsx\n"
            "  we: WE.xlsx\n"
            "  calibration: cal.json\n"
            "  captures: captures\n"
            "  logs: logs\n"
            "sap:\n"
            "  title_must_contain: test\n"
            "  detail_title_substr: test\n"
            "  go_to_list_frac: {{fx: 0.5, fy: 0.5}}\n"
            "timing:\n"
            "  after_select_s: 1.0\n"
            "adaptive_timing:\n"
            "  enabled: true\n"
            "  default_wait: 0.5\n"
            "  min_wait_s: 0.1\n"
            "  max_wait_s: 5.0\n"
            "  profile_path: {}\n".format(profile_path),
            encoding="utf-8",
        )

        rt = load_runtime_config(cfg_path, repo_root=tmp_path)
        assert rt.adaptive_timing_enabled is True
        assert rt.adaptive_timing_config["min_wait_s"] == 0.1
        assert rt.adaptive_timing_config["max_wait_s"] == 5.0

        # Simulate what main() does
        tp = TimingProfile(path=rt.timing_profile_path, config=rt.adaptive_timing_config)
        # Record a sample so apply_to has data
        tp.record("select", 3.0)
        rt.timing = tp.apply_to(rt.timing)

        assert rt.timing["after_select_s"] == 3.0  # learned P50 overrides config

    def test_timing_profile_persisted_in_finish(self, tmp_path):
        """VoidRunner._finish() saves timing profile to disk."""
        from bot.run_void import RuntimeConfig, VoidRunner
        from bot.controller.allowlist import Allowlist

        profile_path = tmp_path / "timing_profile.json"
        rt = RuntimeConfig(
            raw={},
            repo_root=Path.cwd().parent,
            ml_root=Path.cwd(),
            config_id="test",
            batch_size=1,
            row_h=32,
            retries=0,
            confidence_floor=0.0,
            capture_enabled=False,
            capture_required=False,
            wa=tmp_path / "WA.xlsx",
            we=tmp_path / "WE.xlsx",
            calibration=tmp_path / "cal.json",
            captures=tmp_path / "captures",
            logs=tmp_path / "logs",
            title_must_contain="test",
            detail_title_substr="test",
            go_to_list_frac=(0.5, 0.5),
            color_mode="pass_through",
            timing={},
            color_detection_enabled=False,
            color_profile_path=tmp_path / "color_profile.json",
            adaptive_timing_enabled=False,
            timing_profile_path=profile_path,
        )

        tp = TimingProfile(config={"min_wait_s": 0.001, "max_wait_s": 1.0})
        tp.record("dblclick", 1.5)
        runner = VoidRunner(
            rt,
            Allowlist(ops=["123"]),
            {},
            driver=NullDriver(),
            title_fn=lambda: "test",
            rect_fn=lambda: Rect(0, 0, 100, 100),
            dry_run=True,
            color_profile=None,
            timing_profile=tp,
        )
        runner._finish()

        assert profile_path.exists()
        raw = json.loads(profile_path.read_text(encoding="utf-8"))
        assert "samples" in raw
        assert "dblclick" in raw["samples"]
        assert raw["samples"]["dblclick"] == [1.5]
