# -*- coding: utf-8 -*-
"""Phase C: Unit tests for resolve_path(), exit_code_for_summary(), row_target_y(), _archive_excel().

RED → GREEN → REFACTOR: utilities already exist; tests verify contract.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from bot.controller.allowlist import ExcelData
from bot.run_void import (
    ROW_MODE_ANCHOR0,
    ROW_MODE_LEGACY,
    _archive_excel,
    exit_code_for_summary,
    resolve_path,
    row_target_y,
)


# ---------------------------------------------------------------------------
# _archive_excel
# ---------------------------------------------------------------------------


class TestArchiveExcel:
    """_archive_excel() archives Excel file to date-range directory."""

    def test_archives_file_to_correct_dir(self, tmp_path):
        """GIVEN ExcelData with dates WHEN _archive_excel THEN file moved to archive dir."""
        src = tmp_path / "WA.xlsx"
        src.write_text("dummy excel content")
        data = ExcelData(
            rows=[{"op": "123"}],
            date_min="2026-07-01",
            date_max="2026-07-30",
            path=src,
        )

        _archive_excel(data, "WA", tmp_path)

        archive_dir = tmp_path / "archive" / "2026-07-01_to_2026-07-30"
        assert archive_dir.is_dir()
        assert (archive_dir / "WA.xlsx").is_file()
        assert src.exists()  # original stays (copy-only)

    def test_existing_dir_creates_suffixed_copy(self, tmp_path):
        """GIVEN archive dir already exists WHEN _archive_excel THEN file with timestamp suffix."""
        src = tmp_path / "WE.xlsx"
        src.write_text("original content")
        data = ExcelData(
            rows=[{"op": "456"}],
            date_min="2026-08-01",
            date_max="2026-08-15",
            path=src,
        )

        # Create existing archive dir with a file of same name
        archive_dir = tmp_path / "archive" / "2026-08-01_to_2026-08-15"
        archive_dir.mkdir(parents=True)
        existing = archive_dir / "WE.xlsx"
        existing.write_text("existing content")

        _archive_excel(data, "WE", tmp_path)

        # Original name should still exist (pre-existing)
        assert existing.is_file()
        # Suffixed copy should exist
        items = list(archive_dir.iterdir())
        assert len(items) >= 2
        # Original source stays (copy-only)
        assert src.exists()

    def test_no_date_skips_archive(self, tmp_path, caplog):
        """GIVEN ExcelData with None dates WHEN _archive_excel THEN skip with warning."""
        src = tmp_path / "no_date.xlsx"
        src.write_text("content")
        data = ExcelData(
            rows=[],
            date_min=None,
            date_max=None,
            path=src,
        )

        with caplog.at_level("WARNING"):
            _archive_excel(data, "TEST", tmp_path)

        assert "Skipping archive for TEST" in caplog.text
        # File should still exist (not archived)
        assert src.is_file()
        # No archive dir created
        assert not (tmp_path / "archive").exists()

    def test_archives_with_partial_dates_skips(self, tmp_path, caplog):
        """GIVEN ExcelData with only date_min WHEN _archive_excel THEN skip."""
        src = tmp_path / "partial.xlsx"
        src.write_text("content")
        data = ExcelData(
            rows=[{"op": "789"}],
            date_min="2026-09-01",
            date_max=None,
            path=src,
        )

        with caplog.at_level("WARNING"):
            _archive_excel(data, "PARTIAL", tmp_path)

        assert "Skipping archive for PARTIAL" in caplog.text
        assert src.is_file()


class TestResolvePath:
    """resolve_path(repo_root, p) → absolute Path."""

    def test_absolute_path_returned_as_is(self, tmp_path: Path) -> None:
        result = resolve_path(tmp_path, tmp_path / "some" / "path")
        assert result == (tmp_path / "some" / "path")

    def test_relative_path_resolved_against_repo_root(self, tmp_path: Path) -> None:
        repo_root = tmp_path / "repo"
        result = resolve_path(repo_root, "Proyecto ML/configs/config.yaml")
        expected = (repo_root / "Proyecto ML" / "configs" / "config.yaml").resolve()
        assert result == expected

    def test_relative_path_creates_subdir(self, tmp_path: Path) -> None:
        """A relative path with subdirectories is correctly resolved."""
        repo_root = tmp_path / "myrepo"
        result = resolve_path(repo_root, "subdir/file.txt")
        assert result == (repo_root / "subdir" / "file.txt").resolve()

    def test_absolute_with_different_drive_kept_intact(self) -> None:
        """Rooted absolute (or Windows-style) paths stay unchanged."""
        import sys
        abs_p = Path(sys.prefix) / "some" / "file.txt"
        repo = Path("/fake/repo")
        result = resolve_path(repo, abs_p)
        assert result == abs_p.resolve()


class TestExitCodeForSummary:
    """exit_code_for_summary(summary) → int."""

    def test_none_summary_returns_5(self) -> None:
        assert exit_code_for_summary(None) == 5

    def test_success_final_non_stop_returns_0(self) -> None:
        summary = {"final_state": "LOG", "reason": "ok"}
        assert exit_code_for_summary(summary) == 0

    def test_reason_none_returns_0(self) -> None:
        summary = {"final_state": "STOP", "reason": None}
        assert exit_code_for_summary(summary) == 0

    def test_reason_no_detail_returns_0(self) -> None:
        summary = {"final_state": "STOP", "reason": "no_detail"}
        assert exit_code_for_summary(summary) == 0

    def test_capture_required_fail_returns_2(self) -> None:
        summary = {"final_state": "STOP", "reason": "capture_required_fail"}
        assert exit_code_for_summary(summary) == 2

    def test_off_allowlist_returns_3(self) -> None:
        summary = {"final_state": "STOP", "reason": "off_allowlist"}
        assert exit_code_for_summary(summary) == 3

    def test_title_mismatch_returns_3(self) -> None:
        summary = {"final_state": "STOP", "reason": "title_mismatch"}
        assert exit_code_for_summary(summary) == 3

    def test_abort_returns_4(self) -> None:
        summary = {"final_state": "STOP", "reason": "abort"}
        assert exit_code_for_summary(summary) == 4

    def test_unexpected_popup_returns_4(self) -> None:
        summary = {"final_state": "STOP", "reason": "unexpected_popup"}
        assert exit_code_for_summary(summary) == 4

    def test_no_sap_rect_returns_4(self) -> None:
        summary = {"final_state": "STOP", "reason": "no_sap_rect"}
        assert exit_code_for_summary(summary) == 4

    def test_focus_lost_returns_4(self) -> None:
        summary = {"final_state": "STOP", "reason": "focus_lost"}
        assert exit_code_for_summary(summary) == 4

    def test_other_reason_returns_5(self) -> None:
        summary = {"final_state": "STOP", "reason": "some_other_error"}
        assert exit_code_for_summary(summary) == 5


class TestRowTargetY:
    """row_target_y(anchor_y, row_index, row_h, mode) → int."""

    def test_anchor0_mode_row0(self) -> None:
        """anchor_is_row0: row 0 at anchor_y."""
        assert row_target_y(100, 0, 32, ROW_MODE_ANCHOR0) == 100

    def test_anchor0_mode_row1(self) -> None:
        """anchor_is_row0: row 1 at anchor_y + 32."""
        assert row_target_y(100, 1, 32, ROW_MODE_ANCHOR0) == 132

    def test_anchor0_mode_negative_row(self) -> None:
        """Negative row_index still computes correctly."""
        assert row_target_y(100, -1, 32, ROW_MODE_ANCHOR0) == 68

    def test_legacy_mode_row0(self) -> None:
        """legacy_skip_anchor: row 0 at anchor_y + 32 (one offset)."""
        assert row_target_y(100, 0, 32, ROW_MODE_LEGACY) == 132

    def test_legacy_mode_row1(self) -> None:
        """legacy_skip_anchor: row 1 at anchor_y + 64."""
        assert row_target_y(100, 1, 32, ROW_MODE_LEGACY) == 164

    def test_unknown_mode_raises_value_error(self) -> None:
        """Unknown mode string raises ValueError."""
        with pytest.raises(ValueError, match="unknown row_index_mode: bad_mode"):
            row_target_y(100, 0, 32, "bad_mode")

    def test_zero_row_h(self) -> None:
        """row_h=0 means all rows map to anchor_y in anchor0 mode."""
        assert row_target_y(100, 5, 0, ROW_MODE_ANCHOR0) == 100

    def test_default_mode_is_anchor0(self) -> None:
        """Without explicit mode, default is anchor_is_row0."""
        assert row_target_y(200, 2, 30) == 260
