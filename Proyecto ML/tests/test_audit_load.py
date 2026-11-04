# -*- coding: utf-8 -*-
"""Phase C: Unit tests for AuditLog.load_jsonl().

RED → GREEN → REFACTOR: AuditLog already exists; tests verify load contract.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.logging_audit import AuditLog


class TestAuditLogLoadJsonl:
    """AuditLog.load_jsonl(path) → list[dict]."""

    def test_missing_file_returns_empty_list(self) -> None:
        """Non-existent file path returns [] without error."""
        log = AuditLog()
        result = log.load_jsonl(Path("/nonexistent/path.jsonl"))
        assert result == []

    def test_empty_file_returns_empty_list(self, tmp_path: Path) -> None:
        """Empty file returns []."""
        p = tmp_path / "empty.jsonl"
        p.write_text("", encoding="utf-8")
        log = AuditLog()
        result = log.load_jsonl(p)
        assert result == []

    def test_empty_lines_skipped(self, tmp_path: Path) -> None:
        """Lines with only whitespace are skipped."""
        p = tmp_path / "blank.jsonl"
        p.write_text("\n\n  \n\t\n", encoding="utf-8")
        log = AuditLog()
        result = log.load_jsonl(p)
        assert result == []

    def test_malformed_json_raises(self, tmp_path: Path) -> None:
        """Invalid JSON content raises json.JSONDecodeError."""
        p = tmp_path / "bad.jsonl"
        p.write_text('{"valid": true}\nnot json\n{"also valid": 1}', encoding="utf-8")
        log = AuditLog()
        with pytest.raises(json.JSONDecodeError):
            log.load_jsonl(p)

    def test_mixed_valid_and_invalid_raises(self, tmp_path: Path) -> None:
        """If any line is invalid JSON, the whole load raises."""
        p = tmp_path / "mixed.jsonl"
        p.write_text(
            '{"event": "run_start"}\n'
            '{"event": "row_done"}\n'
            "broken\n"
            '{"event": "run_end"}',
            encoding="utf-8",
        )
        log = AuditLog()
        with pytest.raises(json.JSONDecodeError):
            log.load_jsonl(p)

    def test_valid_rows_returned(self, tmp_path: Path) -> None:
        """All valid JSON lines are returned as dicts."""
        p = tmp_path / "valid.jsonl"
        p.write_text(
            '{"event": "run_start", "status": "ok"}\n'
            '{"event": "row_done", "op": "12345", "status": "ok"}\n'
            '{"event": "run_end", "status": "stop", "reason": "batch_done"}\n',
            encoding="utf-8",
        )
        log = AuditLog()
        result = log.load_jsonl(p)
        assert len(result) == 3
        assert result[0]["event"] == "run_start"
        assert result[1]["op"] == "12345"
        assert result[2]["reason"] == "batch_done"

    def test_trailing_newline_handled(self, tmp_path: Path) -> None:
        """Trailing newline at end of file does not create extra entry."""
        p = tmp_path / "trailing.jsonl"
        p.write_text('{"event": "start"}\n{"event": "end"}\n', encoding="utf-8")
        log = AuditLog()
        result = log.load_jsonl(p)
        assert len(result) == 2

    def test_whitespace_around_valid_json_handled(self, tmp_path: Path) -> None:
        """Lines with leading whitespace are stripped and parsed."""
        p = tmp_path / "spaced.jsonl"
        p.write_text('  {"event": "start"}\n\t{"event": "end"}\n', encoding="utf-8")
        log = AuditLog()
        result = log.load_jsonl(p)
        assert len(result) == 2
