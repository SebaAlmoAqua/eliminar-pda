# -*- coding: utf-8 -*-
"""RED/GREEN: allowlist membership, WA-then-WE load, digit normalize."""
from __future__ import annotations

from bot.controller.allowlist import (
    Allowlist,
    ExcelData,
    load_allowlist,
    load_ops_from_xlsx,
    load_workbook_data,
    normalize_op,
)


# ---------------------------------------------------------------------------
# RED/GREEN: ExcelData + load_workbook_data
# ---------------------------------------------------------------------------


def _make_data_sheet(path, headers, rows, sheet_name="Data"):
    """Helper: write a workbook with named sheet, headers, and data rows."""
    openpyxl = __import__("openpyxl")
    from datetime import datetime

    wb = openpyxl.Workbook()
    # Rename default sheet
    default = wb.active
    default.title = sheet_name
    default.append(headers)
    for row in rows:
        default.append(row)
    wb.save(path)


class TestLoadWorkbookData:
    """load_workbook_data() — RED phase tests."""

    def test_reads_all_columns_as_dicts_with_date_range(self, tmp_path):
        """GIVEN workbook with Fecha de creación WHEN load_workbook_data THEN rows + date range."""
        headers = ["Codigo PDA", "Fecha de creación", "Monto", "Nota"]
        from datetime import datetime

        rows = [
            ["123", datetime(2026, 7, 1), 1500.0, "A"],
            ["456", datetime(2026, 7, 15), 2500.0, "B"],
            ["789", datetime(2026, 7, 30), 3500.0, "C"],
        ]
        path = tmp_path / "test_wa.xlsx"
        _make_data_sheet(path, headers, rows)

        data = load_workbook_data(path)

        assert len(data.rows) == 3
        assert data.rows[0]["Codigo PDA"] == "123"
        assert data.rows[0]["Fecha de creación"] == datetime(2026, 7, 1)
        assert data.rows[1]["Monto"] == 2500.0
        assert data.rows[2]["Nota"] == "C"
        assert data.date_min == "2026-07-01"
        assert data.date_max == "2026-07-30"
        assert data.path == path

    def test_missing_fecha_de_creacion_returns_none_dates(self, tmp_path):
        """GIVEN workbook without Fecha de creación WHEN load_workbook_data THEN dates are None."""
        headers = ["Col A", "Col B"]
        rows = [["x", "y"], ["z", "w"]]
        path = tmp_path / "no_date.xlsx"
        _make_data_sheet(path, headers, rows)

        data = load_workbook_data(path)

        assert len(data.rows) == 2
        assert data.rows[0]["Col A"] == "x"
        assert data.date_min is None
        assert data.date_max is None

    def test_empty_workbook_returns_empty_rows_and_none_dates(self, tmp_path):
        """GIVEN workbook with only headers WHEN load_workbook_data THEN empty rows, None dates."""
        headers = ["Fecha de creación", "Value"]
        path = tmp_path / "empty.xlsx"
        _make_data_sheet(path, headers, [])

        data = load_workbook_data(path)

        assert data.rows == []
        assert data.date_min is None
        assert data.date_max is None

    def test_date_min_max_with_single_row(self, tmp_path):
        """GIVEN single row with Fecha de creación WHEN load_workbook_data THEN date_min == date_max."""
        from datetime import datetime

        headers = ["Fecha de creación", "Value"]
        rows = [[datetime(2026, 5, 10), "only"]]
        path = tmp_path / "single.xlsx"
        _make_data_sheet(path, headers, rows)

        data = load_workbook_data(path)

        assert len(data.rows) == 1
        assert data.date_min == "2026-05-10"
        assert data.date_max == "2026-05-10"

    def test_handles_non_data_sheet_name(self, tmp_path):
        """GIVEN workbook with default sheet (not "Data") WHEN load_workbook_data THEN reads active sheet."""
        from datetime import datetime

        headers = ["Fecha de creación", "Valor"]
        rows = [[datetime(2026, 3, 1), "test"]]
        path = tmp_path / "custom_sheet.xlsx"
        _make_data_sheet(path, headers, rows, sheet_name="Sheet1")

        data = load_workbook_data(path)

        assert len(data.rows) == 1
        assert data.date_min == "2026-03-01"

    def test_file_not_found_raises(self, tmp_path):
        """GIVEN missing file WHEN load_workbook_data THEN raises FileNotFoundError."""
        import pytest

        missing = tmp_path / "does_not_exist.xlsx"
        with pytest.raises(FileNotFoundError):
            load_workbook_data(missing)


def test_normalize_op_digits_and_excel_float():
    assert normalize_op("2786509475") == "2786509475"
    assert normalize_op(2786509475) == "2786509475"
    assert normalize_op(2786509475.0) == "2786509475"
    assert normalize_op("  2786509475.0 ") == "2786509475"
    assert normalize_op(None) is None
    assert normalize_op("") is None
    assert normalize_op("not-a-code") is None
    assert normalize_op("PDA-ABC") is None


def test_contains_false_for_off_list():
    al = Allowlist(ops=["111", "222"])
    assert al.contains("111") is True
    assert al.contains("222") is True
    assert al.contains("999") is False
    assert al.contains(None) is False
    assert al.contains("111.0") is True  # normalize


def test_wa_then_we_load_order(tmp_xlsx):
    wa = tmp_xlsx("WA.xlsx", ["100", "200", "100"])  # dedupe within file
    we = tmp_xlsx("WE.xlsx", ["200", "300"])  # 200 already in WA
    al = load_allowlist(wa, we)
    assert al.sources == ("WA", "WE")
    assert al.as_list() == ["100", "200", "300"]
    assert al.contains("300")
    assert not al.contains("999")


def test_wa_only_when_we_missing(tmp_xlsx, tmp_path):
    wa = tmp_xlsx("WA.xlsx", ["55"])
    missing = tmp_path / "nope_WE.xlsx"
    al = load_allowlist(wa, missing)
    assert al.sources == ("WA",)
    assert al.contains("55")


def test_load_ops_finds_pda_header(tmp_path):
    openpyxl = __import__("openpyxl")
    path = tmp_path / "custom.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["foo", "Codigo PDA", "bar"])
    ws.append(["x", "424242", "y"])
    ws.append(["x", "notdigit", "y"])
    wb.save(path)
    ops = load_ops_from_xlsx(path)
    assert ops == ["424242"]
