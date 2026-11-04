# -*- coding: utf-8 -*-
"""Tests for reporte_stats readers + pure aggregators (T2-T6).

Covers: audit JSONL reader (T2), demand reader + normalize_op copy (T3),
final_status_per_op LAST-status-wins (T4/Scenario 2), day_bucket_from_run_id
(T5/Scenario 7), daily aggregate builder (T6).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_audit(tmp_path: Path, name: str, lines: list[dict]) -> Path:
    p = tmp_path / name
    p.write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in lines) + "\n",
                 encoding="utf-8")
    return p


class TestNormalizeOpCopy:
    """T3 — verbatim copy of bot.controller.allowlist.normalize_op."""

    def test_float_int_normalized(self, rs_module):
        assert rs_module.normalize_op(2.786509475e9) == "2786509475"

    def test_trailing_dot_zero(self, rs_module):
        assert rs_module.normalize_op("2786509475.0") == "2786509475"

    def test_digit_string(self, rs_module):
        assert rs_module.normalize_op("2788372912") == "2788372912"

    def test_none_and_bool(self, rs_module):
        assert rs_module.normalize_op(None) is None
        assert rs_module.normalize_op(True) is None

    def test_negative(self, rs_module):
        assert rs_module.normalize_op(-5) is None
        assert rs_module.normalize_op(-1.2) is None

    def test_matches_origin_contract(self, rs_module):
        from bot.controller.allowlist import normalize_op as orig
        for v in [None, True, 5, -3, 2.786509475e9, "2786509475", "2786509475.0",
                  "abc", "1.2e3", 0.0, -0.0]:
            assert rs_module.normalize_op(v) == orig(v), f"diverged on {v!r}"


class TestAuditReader:
    """T2 — read audit_*.jsonl grouped by run_id; status enum ok/skip/stop."""

    def test_reads_grouped_by_run_id(self, rs_module, tmp_path):
        _write_audit(tmp_path, "audit_20260724_104251.jsonl", [
            {"ts_iso": "2026-07-24T13:42:51Z", "event": "run_start", "op": None,
             "status": None, "reason": None},
            {"ts_iso": "2026-07-24T13:42:51Z", "event": "skip", "op": None,
             "status": "skip", "reason": "no_detail"},
        ])
        _write_audit(tmp_path, "audit_20260724_111155.jsonl", [
            {"ts_iso": "2026-07-24T14:12:03Z", "event": "voided", "op": "2788370451",
             "status": "ok", "reason": None},
        ])
        runs, unknown = rs_module.read_audit_events(tmp_path)
        ids = [r.run_id for r in runs]
        assert ids == ["20260724_104251", "20260724_111155"]
        assert len(runs[0].events) == 2
        assert len(runs[1].events) == 1

    def test_unknown_status_collected_fail_open(self, rs_module, tmp_path):
        _write_audit(tmp_path, "audit_20260724_104251.jsonl", [
            {"ts_iso": "...", "event": "run_start", "op": None, "status": None, "reason": None},
            {"ts_iso": "...", "event": "ghost", "op": "123", "status": "ghost", "reason": None},
        ])
        runs, unknown = rs_module.read_audit_events(tmp_path)
        # does not crash, run is read, ghost surfaced
        assert len(runs) == 1
        assert "ghost" in unknown.statuses

    def test_no_audit_dir(self, rs_module, tmp_path):
        runs, unknown = rs_module.read_audit_events(tmp_path / "missing")
        assert runs == []
        assert unknown.statuses == []


class TestFinalStatusPerOp:
    """T4/Scenario 2 — LAST-status-wins per (run_id, op)."""

    def test_skip_then_voided_is_voided(self, rs_module):
        events = [
            {"event": "skip", "op": "2788468402", "status": "skip", "reason": "non_voidable"},
            {"event": "voided", "op": "2788468402", "status": "ok", "reason": None},
        ]
        last, null_tally = rs_module.final_status_per_op(events)
        assert last == {"2788468402": rs_module.VOIDED_OUTCOME}
        assert null_tally.get(rs_module.SKIP_ND_OUTCOME, 0) == 0

    def test_voided_then_skip_is_skip(self, rs_module):
        events = [
            {"event": "voided", "op": "1", "status": "ok"},
            {"event": "skip", "op": "1", "status": "skip", "reason": "non_voidable"},
        ]
        last, _ = rs_module.final_status_per_op(events)
        assert last == {"1": rs_module.SKIP_NV_OUTCOME}

    def test_op_null_no_detail_tally_not_joined(self, rs_module):
        events = [
            {"event": "skip", "op": None, "status": "skip", "reason": "no_detail"},
            {"event": "skip", "op": None, "status": "skip", "reason": "no_detail"},
        ]
        last, null_tally = rs_module.final_status_per_op(events)
        assert last == {}  # null op not in the known-ops dict
        assert null_tally[rs_module.SKIP_ND_OUTCOME] == 2

    def test_lifecycle_events_ignored(self, rs_module):
        events = [
            {"event": "run_start", "op": None, "status": None},
            {"event": "run_end", "op": None, "status": None, "voided": 1, "skipped": 0, "stopped": 0},
            {"event": "voided", "op": "9", "status": "ok"},
        ]
        last, _ = rs_module.final_status_per_op(events)
        assert last == {"9": rs_module.VOIDED_OUTCOME}

    def test_ok_means_voided(self, rs_module):
        # Confirms the R7 mapping from logging_audit semantics.
        events = [{"event": "voided", "op": "2788370451", "status": "ok"}]
        last, _ = rs_module.final_status_per_op(events)
        assert last["2788370451"] == rs_module.VOIDED_OUTCOME


class TestBuildDailyTable:
    """T6 — daily aggregate table column set + happy-path single-run."""

    def _make_xlsx(self, path: Path, wa_ops: list[str], we_ops: list[str], base_date=None) -> None:
        import openpyxl
        from datetime import datetime
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Fecha de creación", "Operación PDA", "", "Tipo de documento", ""])
        dt = base_date or datetime(2026, 7, 24)
        for op in wa_ops:
            ws.append([dt, op, "", "WA", ""])
        for op in we_ops:
            ws.append([dt, op, "", "WE", ""])
        wb.save(path)

    def test_columns_exact(self, rs_module):
        demand_by_day = {}
        runs = []
        df = rs_module.build_daily_table(demand_by_day, runs)
        assert list(df.columns) == rs_module.DAILY_COLUMNS

    def test_happy_path_single_run(self, rs_module, tmp_path):
        logs = tmp_path / "logs"
        flujos = tmp_path / "flujos"
        logs.mkdir()
        flujos.mkdir()
        self._make_xlsx(flujos / "WA.xlsx",
                        ["2788370451", "2788372912"], [])
        _write_audit(logs, "audit_20260724_104251.jsonl", [
            {"event": "run_start", "op": None, "status": None, "reason": None},
            {"event": "voided", "op": "2788370451", "status": "ok", "reason": None},
            {"event": "skip", "op": "2788372912", "status": "skip", "reason": "non_voidable"},
            {"event": "skip", "op": None, "status": "skip", "reason": "no_detail"},
            {"event": "run_end", "op": None, "status": None, "voided": 1, "skipped": 2, "stopped": 0},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        demand_rows = rs_module.read_demand_v2(str(flujos / "*.xlsx"))
        demand_by_day = rs_module.aggregate_demand(demand_rows)
        df = rs_module.build_daily_table(demand_by_day, runs)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["fecha"] == "2026-07-24"
        assert row["demanda_wa"] == 2
        assert row["demanda_we"] == 0
        assert row["demanda_total"] == 2
        assert row["eliminados_wa"] == 1
        assert row["eliminados_we"] == 0
        assert row["eliminados_total"] == 1
        assert row["pct_wa"] == 50
        assert row["pct_we"] == 0
        assert row["pct_total"] == 50

    def test_dedup_skip_then_voided_counts_once(self, rs_module, tmp_path):
        logs = tmp_path / "logs"; logs.mkdir()
        _write_audit(logs, "audit_20260724_104251.jsonl", [
            {"event": "skip", "op": "2788468402", "status": "skip", "reason": "non_voidable"},
            {"event": "voided", "op": "2788468402", "status": "ok", "reason": None},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        demand_by_day = {}
        df = rs_module.build_daily_table(demand_by_day, runs)
        row = df.iloc[0]
        assert row["eliminados_total"] == 1