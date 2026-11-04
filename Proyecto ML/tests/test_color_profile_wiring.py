"""Tests for ColorProfile Wiring (Module B) — B.1 through B.4."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.color_detect import ColorProfile
from bot.run_void import VoidRunner, load_runtime_config
from bot.controller.actions import NullDriver
from bot.controller.allowlist import Allowlist
from bot.sap_window import Rect

ML_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_ROOT.parent


# ── B.4: Config flag ─────────────────────────────────────────────────────────

class TestConfigFlag:
    """B.4 — color_detection.enabled: true in config.yaml."""

    def test_config_parses_enabled_flag(self):
        """load_runtime_config must detect color_detection.enabled: true."""
        rt = load_runtime_config(
            ML_ROOT / "configs" / "config.yaml",
            repo_root=REPO_ROOT,
        )
        assert rt.color_detection_enabled is True


# ── B.1: ColorProfile creation ───────────────────────────────────────────────

class TestColorProfileWiring:
    """B.1 — ColorProfile created at startup from config path."""

    def test_profile_loads_existing_file(self, tmp_path):
        """Load existing profile JSON with prior samples."""
        path = tmp_path / "color_profile.json"
        path.write_text(json.dumps({
            "red_samples": [[180, 50, 40], [200, 30, 20]],
            "green_samples": [[40, 160, 60]],
            "learned_thresholds": None,
            "sample_count": 3,
        }))
        profile = ColorProfile(path)
        assert len(profile.red_samples) == 2
        assert len(profile.green_samples) == 1
        assert profile.sample_count == 3

    def test_profile_creates_default_when_missing(self, tmp_path):
        """Missing file → empty profile, no error."""
        path = tmp_path / "nonexistent.json"
        profile = ColorProfile(path)
        assert len(profile.red_samples) == 0
        assert len(profile.green_samples) == 0
        assert profile.sample_count == 0

    def test_profile_wired_into_runner(self, tmp_path, mini_runtime, sample_calibration_dict):
        """ColorProfile created from config path and passed to VoidRunner."""
        profile_path = tmp_path / "color_profile.json"
        profile_path.write_text(json.dumps({
            "red_samples": [[180, 50, 40]],
            "green_samples": [[40, 160, 60]],
        }))
        rt = mini_runtime(batch_size=5)
        rt.color_profile_path = profile_path
        profile = ColorProfile(rt.color_profile_path)
        assert profile is not None

        runner = VoidRunner(
            rt,
            Allowlist(ops=["123456"]),
            sample_calibration_dict,
            driver=NullDriver(),
            title_fn=lambda: "Softproviding Core - list",
            rect_fn=lambda: Rect(0, 0, 960, 1080),
            color_profile=profile,
            max_rows=1,
            dry_run=True,
        )
        assert runner.color_profile is profile
        assert runner.color_profile.sample_count == 2


# ── B.2: color_fn injection ─────────────────────────────────────────────────

class TestColorFnInjection:
    """B.2 — color_fn injected when enabled, None when disabled."""

    def test_color_fn_injected_when_enabled(self, mini_runtime, sample_calibration_dict):
        """color_fn is set when color_detection_enabled=True."""
        rt = mini_runtime(batch_size=1)
        rt.color_detection_enabled = True
        profile = ColorProfile(rt.color_profile_path)

        def mock_color_fn(x, y):
            return (40, 160, 60)

        runner = VoidRunner(
            rt,
            Allowlist(ops=["123456"]),
            sample_calibration_dict,
            driver=NullDriver(),
            title_fn=lambda: "detail",
            rect_fn=lambda: Rect(0, 0, 960, 1080),
            color_fn=mock_color_fn,
            color_profile=profile,
            max_rows=1,
            dry_run=True,
        )
        assert runner.color_fn is not None
        assert runner.color_fn(100, 200) == (40, 160, 60)

    def test_color_fn_none_when_disabled(self, mini_runtime, sample_calibration_dict):
        """color_fn is None when color_detection_enabled=False."""
        rt = mini_runtime(batch_size=1)
        rt.color_detection_enabled = False
        profile = ColorProfile(rt.color_profile_path)

        runner = VoidRunner(
            rt,
            Allowlist(ops=["123456"]),
            sample_calibration_dict,
            driver=NullDriver(),
            title_fn=lambda: "detail",
            rect_fn=lambda: Rect(0, 0, 960, 1080),
            color_profile=profile,
            max_rows=1,
            dry_run=True,
        )
        assert runner.color_fn is None


# ── B.3: Persist in _finish ──────────────────────────────────────────────────

class TestPersistInFinish:
    """B.3 — ColorProfile.persist() called in VoidRunner._finish()."""

    def test_persist_called_when_profile_exists(self, tmp_path, mini_runtime, sample_calibration_dict):
        """Run with ColorProfile → persist() writes file at end."""
        profile_path = tmp_path / "color_profile.json"
        rt = mini_runtime(batch_size=5)
        rt.color_profile_path = profile_path
        rt.color_detection_enabled = True

        profile = ColorProfile(profile_path)
        profile.append_sample((180, 50, 40), "red")
        profile.append_sample((40, 160, 60), "green")

        def mock_color_fn(x, y):
            return (40, 160, 60)

        runner = VoidRunner(
            rt,
            Allowlist(ops=["123456"]),
            sample_calibration_dict,
            driver=NullDriver(),
            title_fn=lambda: "Operación PDA 123456 - Softproviding Core",
            rect_fn=lambda: Rect(0, 0, 960, 1080),
            color_fn=mock_color_fn,
            color_profile=profile,
            max_rows=1,
            dry_run=True,
        )
        runner.run()

        # _finish() should have persisted the profile
        assert profile_path.exists()
        data = json.loads(profile_path.read_text(encoding="utf-8"))
        assert "red_samples" in data
        assert "green_samples" in data
        assert data["sample_count"] >= 2