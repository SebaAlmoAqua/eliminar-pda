# -*- coding: utf-8 -*-
"""P1-8: reconstruct must not count run_end / run_start as voided."""
from __future__ import annotations

from bot.logging_audit import AuditLog, reconstruct_summary


def test_run_end_with_ok_status_not_voided(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    log.emit("run_start", status=None)
    log.emit("voided", op="111", status="ok")
    log.emit("run_end", status="ok", reason=None, voided=1, skipped=0, stopped=0)
    summary = reconstruct_summary(log.events)
    assert summary["counts"]["voided"] == 1
    assert all(r.get("event") != "run_end" for r in summary["voided"])
    assert all(r.get("event") != "run_start" for r in summary["voided"])


def test_run_end_stop_status_not_extra_stopped(tmp_path):
    log = AuditLog(tmp_path / "b.jsonl")
    log.emit("stop", op="9", status="stop", reason="off_allowlist")
    log.emit("run_end", status="stop", reason="off_allowlist")
    summary = reconstruct_summary(log.events)
    assert summary["counts"]["stopped"] == 1
