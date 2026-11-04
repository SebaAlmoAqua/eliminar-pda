# -*- coding: utf-8 -*-
"""Tests for reporte_stats rollups + renderers + schema-drift + idempotency
(T9-T13/Scenarios 5,6,9)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import reporte_stats as rs_mod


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


def _simple_daily():
    import pandas as pd
    return pd.DataFrame([{
        "fecha": "2026-07-24",
        "demanda_wa": 5, "demanda_we": 3, "demanda_total": 8,
        "eliminados_wa": 3, "eliminados_we": 1, "eliminados_total": 4,
        "pct_wa": 38, "pct_we": 12, "pct_total": 50,
    }])


# ---------------------------------------------------------------------------
# T9 — weekly/monthly rollups
# ---------------------------------------------------------------------------
class TestRollups:

    def test_weekly_empty_renders_sin_datos_frame(self, rs_module):
        import pandas as pd
        daily = pd.DataFrame(columns=rs_module.DAILY_COLUMNS)
        wk = rs_module.rollup_weekly(daily)
        assert wk.empty
        assert "semana" in list(wk.columns)

    def test_monthly_empty_renders_sin_datos_frame(self, rs_module):
        import pandas as pd
        daily = pd.DataFrame(columns=rs_module.DAILY_COLUMNS)
        men = rs_module.rollup_monthly(daily)
        assert men.empty
        assert "mes" in list(men.columns)

    def test_weekly_sums_daily(self, rs_module):
        import pandas as pd
        daily = pd.DataFrame([
            {"fecha": "2026-07-24", "demanda_wa": 5, "demanda_we": 2, "demanda_total": 7,
             "eliminados_wa": 2, "eliminados_we": 1, "eliminados_total": 3,
             "pct_wa": 29, "pct_we": 14, "pct_total": 43},
            {"fecha": "2026-07-25", "demanda_wa": 1, "demanda_we": 1, "demanda_total": 2,
             "eliminados_wa": 0, "eliminados_we": 0, "eliminados_total": 0,
             "pct_wa": 0, "pct_we": 0, "pct_total": 0},
        ])
        wk = rs_module.rollup_weekly(daily)
        assert len(wk) == 1
        assert wk.iloc[0]["demanda_wa"] == 6
        assert wk.iloc[0]["eliminados_total"] == 3

    def test_monthly_sums_daily(self, rs_module):
        import pandas as pd
        daily = pd.DataFrame([
            {"fecha": "2026-07-24", "demanda_wa": 5, "demanda_we": 2, "demanda_total": 7,
             "eliminados_wa": 2, "eliminados_we": 1, "eliminados_total": 3,
             "pct_wa": 29, "pct_we": 14, "pct_total": 43},
            {"fecha": "2026-08-01", "demanda_wa": 2, "demanda_we": 0, "demanda_total": 2,
             "eliminados_wa": 1, "eliminados_we": 0, "eliminados_total": 1,
             "pct_wa": 50, "pct_we": 0, "pct_total": 50},
        ])
        men = rs_module.rollup_monthly(daily)
        assert list(men["mes"]) == ["2026-07", "2026-08"]
        assert men.iloc[0]["eliminados_total"] == 3
        assert men.iloc[1]["eliminados_total"] == 1


# ---------------------------------------------------------------------------
# T10/T11/T12 — renderers + dry-run badge (Scenario 5) + schema-drift (Scenario 6)
# ---------------------------------------------------------------------------
class TestRenderers:

    def test_html_includes_dry_run_badge(self, rs_module, tmp_path):
        daily = _simple_daily()
        weekly = rs_module.rollup_weekly(daily)
        monthly = rs_module.rollup_monthly(daily)
        out = tmp_path / "reporte.html"
        rs_module.render_html(daily, weekly, monthly, rs_module.UnknownValues(), out)
        txt = out.read_text(encoding="utf-8")
        # footnote text (Option c) must be present
        assert "Datos preliminares" in txt
        # self-contained: no remote CDN / no http(s) references
        assert "http://" not in txt
        assert "https://" not in txt

    def test_html_schema_drift_section(self, rs_module, tmp_path):
        daily = _simple_daily()
        weekly = rs_module.rollup_weekly(daily)
        monthly = rs_module.rollup_monthly(daily)
        uv = rs_module.UnknownValues()
        uv.add_status("ghost")
        out = tmp_path / "reporte.html"
        rs_module.render_html(daily, weekly, monthly, uv, out)
        txt = out.read_text(encoding="utf-8")
        assert "ghost" not in txt  # unknown_values section removed from HTML
        # HTML still renders fine
        assert "2026-07-24" in txt
        assert "Reporte" in txt

    def test_excel_sheets_and_dry_run_badge(self, rs_module, tmp_path):
        daily = _simple_daily()
        weekly = rs_module.rollup_weekly(daily)
        monthly = rs_module.rollup_monthly(daily)
        out = tmp_path / "reporte.xlsx"
        rs_module.render_excel(daily, weekly, monthly, rs_module.UnknownValues(), out)
        import openpyxl
        wb = openpyxl.load_workbook(out)
        sheets = wb.sheetnames
        assert sheets == ["Diario", "Semanal", "Mensual"]

    def test_excel_no_now_volatile(self, rs_module, tmp_path):
        daily = _simple_daily()
        out = tmp_path / "reporte.xlsx"
        rs_module.render_excel(daily, rs_module.rollup_weekly(daily),
                               rs_module.rollup_monthly(daily), rs_module.UnknownValues(), out)
        import openpyxl
        wb = openpyxl.load_workbook(out)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if c.value is not None and isinstance(c.value, str):
                        assert "=NOW" not in c.value.upper()
                        assert "=TODAY" not in c.value.upper()

    def test_schema_drift_does_not_crash_e2e(self, rs_module, tmp_path):
        logs = tmp_path / "logs"; logs.mkdir()
        _write_audit(logs, "audit_20260724_100000.jsonl", [
            {"event": "run_start", "op": None, "status": None, "reason": None},
            {"event": "ghost", "op": "1", "status": "ghost", "reason": None},
            {"event": "run_end", "op": None, "status": None, "final_state": "OK"},
        ])
        runs, unknown = rs_module.read_audit_events(logs)
        demand_by_day = {}
        df = rs_module.build_daily_table(demand_by_day, runs, unknown)
        assert "ghost" in unknown.statuses
        assert df.iloc[0]["eliminados_total"] == 0


# ---------------------------------------------------------------------------
# T13 — idempotency / determinism (Scenario 9)
# ---------------------------------------------------------------------------
class TestIdempotency:

    def test_two_run_html_byte_identical(self, rs_module, tmp_path):
        daily = _simple_daily()
        weekly = rs_module.rollup_weekly(daily)
        monthly = rs_module.rollup_monthly(daily)
        out1 = tmp_path / "r1.html"
        out2 = tmp_path / "r2.html"
        rs_module.render_html(daily, weekly, monthly, rs_module.UnknownValues(), out1)
        rs_module.render_html(daily, weekly, monthly, rs_module.UnknownValues(), out2)
        assert out1.read_bytes() == out2.read_bytes()

    def test_two_run_excel_byte_identical(self, rs_module, tmp_path):
        daily = _simple_daily()
        weekly = rs_module.rollup_weekly(daily)
        monthly = rs_module.rollup_monthly(daily)
        out1 = tmp_path / "r1.xlsx"
        out2 = tmp_path / "r2.xlsx"
        rs_module.render_excel(daily, weekly, monthly, rs_module.UnknownValues(), out1)
        rs_module.render_excel(daily, weekly, monthly, rs_module.UnknownValues(), out2)
        assert out1.read_bytes() == out2.read_bytes()

    def test_two_full_runs_diario_rows_identical(self, rs_module, tmp_path):
        logs = tmp_path / "logs"; logs.mkdir()
        _write_audit(logs, "audit_20260724_100000.jsonl", [
            {"event": "voided", "op": "1", "status": "ok"},
        ])
        runs, _ = rs_module.read_audit_events(logs)
        out1 = tmp_path / "o1"; out2 = tmp_path / "o2"
        out1.mkdir(); out2.mkdir()
        demand_by_day = {}
        for out in (out1, out2):
            d = rs_module.build_daily_table(demand_by_day, runs)
            rs_module.render_excel(d, rs_module.rollup_weekly(d),
                                   rs_module.rollup_monthly(d), rs_module.UnknownValues(),
                                   out / "reporte.xlsx")
        import openpyxl
        def diario_rows(p):
            wb = openpyxl.load_workbook(p)
            ws = wb["Diario"]
            return [tuple(c.value for c in row) for row in ws.iter_rows(min_row=2)]
        assert diario_rows(out1 / "reporte.xlsx") == diario_rows(out2 / "reporte.xlsx")