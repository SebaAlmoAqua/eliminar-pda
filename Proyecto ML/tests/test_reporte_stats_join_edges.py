# -*- coding: utf-8 -*-
"""Tests for reporte_stats join + edge rows (T7-T8/Scenarios 3,4,8)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_audit(tmp: Path, name: str, lines: list[dict]) -> None:
    (tmp / name).write_text(
        "\n".join(json.dumps(l, ensure_ascii=False) for l in lines) + "\n",
        encoding="utf-8",
    )


def _make_xlsx(path: Path, wa_ops: list[str], we_ops: list[str], base_date=None) -> None:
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


class TestDemandThroughputJoin:
    """T7 — per-day demand/throughput join columns cover R4 fully."""

    def test_multi_run_union_same_day(self, rs_module, tmp_path):
        logs = tmp_path / "logs"; logs.mkdir()
        _write_audit(logs, "audit_20260724_100000.jsonl", [
            {"event": "voided", "op": "100", "status": "ok"},
        ])
        _write_audit(logs, "audit_20260724_130000.jsonl", [
            {"event": "voided", "op": "200", "status": "ok"},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        demand_by_day = {}
        df = rs_module.build_daily_table(demand_by_day, runs)
        row = df.iloc[0]
        assert row["eliminados_total"] == 2  # union across two runs

    def test_run_end_only_produces_no_eliminations(self, rs_module, tmp_path):
        logs = tmp_path / "logs"; logs.mkdir()
        _write_audit(logs, "audit_20260724_100000.jsonl", [
            {"event": "run_end", "op": None, "status": None},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        demand_by_day = {}
        df = rs_module.build_daily_table(demand_by_day, runs)
        assert len(df) == 1
        assert df.iloc[0]["eliminados_total"] == 0
        assert df.iloc[0]["demanda_total"] == 0


class TestEdgeRows:
    """T8 — no_runs (Scenario 3), orphan_run (Scenario 4), op:null skip_no_detail
    not joined (Scenario 8), empty day no row (R9d)."""

    def test_no_runs_edge(self, rs_module, tmp_path):
        flujos = tmp_path / "flujos"
        flujos.mkdir()
        _make_xlsx(flujos / "WA.xlsx", ["10", "20"], [])
        # no audit file at all
        runs, _ = rs_module.read_audit_events(tmp_path / "nologs")
        demand_rows = rs_module.read_demand_v2(str(flujos / "*.xlsx"))
        demand_by_day = rs_module.aggregate_demand(demand_rows)
        df = rs_module.build_daily_table(demand_by_day, runs)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["fecha"] == "2026-07-24"
        assert row["demanda_wa"] == 2
        assert row["eliminados_total"] == 0

    def test_orphan_run_edge(self, rs_module, tmp_path):
        logs = tmp_path / "logs"; logs.mkdir()
        _write_audit(logs, "audit_20260723_100000.jsonl", [
            {"event": "voided", "op": "1", "status": "ok"},
            {"event": "run_end", "op": None, "status": None, "final_state": "OK"},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        demand_by_day = {}
        df = rs_module.build_daily_table(demand_by_day, runs)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["fecha"] == "2026-07-23"
        assert row["demanda_wa"] == 0
        assert row["demanda_we"] == 0
        assert row["eliminados_total"] == 1

    def test_null_op_skip_keeps_demand_zero_eliminations(self, rs_module, tmp_path):
        logs = tmp_path / "logs"
        flujos = tmp_path / "flujos"
        logs.mkdir()
        flujos.mkdir()
        _make_xlsx(flujos / "WA.xlsx", ["55"], [])
        _write_audit(logs, "audit_20260724_100000.jsonl", [
            {"event": "skip", "op": None, "status": "skip", "reason": "no_detail"},
            {"event": "run_end", "op": None, "status": None},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        demand_rows = rs_module.read_demand_v2(str(flujos / "*.xlsx"))
        demand_by_day = rs_module.aggregate_demand(demand_rows)
        df = rs_module.build_daily_table(demand_by_day, runs)
        row = df.iloc[0]
        assert row["demanda_wa"] == 1
        assert row["eliminados_total"] == 0

    def test_empty_day_no_row(self, rs_module, tmp_path):
        demand_by_day = {}
        runs, _ = rs_module.read_audit_events(tmp_path / "nologs")
        df = rs_module.build_daily_table(demand_by_day, runs)
        assert df.empty