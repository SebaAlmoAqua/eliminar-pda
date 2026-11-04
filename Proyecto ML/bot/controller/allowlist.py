# -*- coding: utf-8 -*-
"""Excel allowlist authority — WA then WE. No UI."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import openpyxl

__all__ = [
    "ExcelData",
    "normalize_op",
    "load_ops_from_xlsx",
    "classify_xlsx_files",
    "load_allowlist",
    "load_workbook_data",
    "Allowlist",
]


@dataclass
class ExcelData:
    """Full row data + date range extracted from one WA/WE workbook."""

    rows: list[dict]        # all rows as dict[header, value]
    date_min: str | None    # YYYY-MM-DD or None
    date_max: str | None    # YYYY-MM-DD or None
    path: Path              # original file path


def load_workbook_data(path: str | Path) -> ExcelData:
    """Read all rows from *active sheet* as dicts and extract date range.

    Returns ExcelData with:
        rows     — list of dict[header, value] for each data row (row 2+)
        date_min — min of "Fecha de creación" as YYYY-MM-DD, or None
        date_max — max of "Fecha de creación" as YYYY-MM-DD, or None
        path     — resolved Path
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"workbook not found: {path}")

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        rows_iter = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows_iter:
        return ExcelData(rows=[], date_min=None, date_max=None, path=path)

    headers = [str(h).strip() if h is not None else "" for h in rows_iter[0]]
    rows: list[dict] = []
    fecha_values: list[datetime] = []

    # Find "Fecha de creación" column index
    fecha_col: int | None = None
    for i, h in enumerate(headers):
        if "fecha de creación" in h.lower():
            fecha_col = i
            break

    for r in rows_iter[1:]:
        if not r:
            continue
        row_dict: dict[str, object] = {}
        for i, h in enumerate(headers):
            if i < len(r):
                row_dict[h] = r[i]
            else:
                row_dict[h] = None
        rows.append(row_dict)

        # Collect datetime values from Fecha de creación column
        if fecha_col is not None and fecha_col < len(r):
            val = r[fecha_col]
            if isinstance(val, datetime):
                fecha_values.append(val)

    date_min: str | None = None
    date_max: str | None = None
    if fecha_values:
        date_min = min(fecha_values).strftime("%Y-%m-%d")
        date_max = max(fecha_values).strftime("%Y-%m-%d")

    return ExcelData(rows=rows, date_min=date_min, date_max=date_max, path=path)


def normalize_op(value) -> str | None:
    """Normalize a PDA op cell to a digit string, or None if not a code.

    Handles Excel floats and scientific notation (e.g. 2.786509475e9 ->
    '2786509475'). Plain digit strings keep integer part only after a
    single trailing '.0'-style decimal, without truncating scientific forms.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        if value < 0:
            return None
        return str(value)
    if isinstance(value, float):
        if value != value or value < 0:  # NaN / negative
            return None
        as_int = int(round(value))
        if abs(value - as_int) < 1e-6:
            return str(as_int)
        return None

    s = str(value).strip().replace(" ", "")
    if not s:
        return None
    low = s.lower()
    if "e" in low:
        try:
            return normalize_op(float(s))
        except ValueError:
            return None
    if s.isdigit():
        return s
    # trailing .0 from Excel display (not scientific)
    if "." in s:
        whole, _, frac = s.partition(".")
        if whole.isdigit() and (not frac or set(frac) <= {"0"}):
            return whole
    return None


def _find_pda_column(headers: list[str]) -> int:
    for i, h in enumerate(headers):
        if "pda" in h.lower():
            return i
    # Default column index 1 (second col) matches rpa_void_loop heritage
    return 1 if len(headers) > 1 else 0


def load_ops_from_xlsx(path: str | Path) -> list[str]:
    """Load ordered unique-preserving PDA ops from one workbook."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"allowlist workbook not found: {path}")

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows:
        return []

    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    col = _find_pda_column(headers)
    ops: list[str] = []
    seen: set[str] = set()
    for r in rows[1:]:
        if not r:
            continue
        if col >= len(r):
            continue
        op = normalize_op(r[col])
        if op is None:
            continue
        if op not in seen:
            seen.add(op)
            ops.append(op)
    return ops


def classify_xlsx_files(
    directory: str | Path,
) -> tuple[list[Path], list[Path]]:
    """Scan a directory for .xlsx files and classify them as WA or WE by content.

    Reads the "Tipo de documento" column from the first data row of each file.
    Returns (wa_files, we_files) sorted by modification time (newest first).
    """
    directory = Path(directory)
    if not directory.is_dir():
        return [], []

    wa_files: list[Path] = []
    we_files: list[Path] = []

    for fpath in sorted(directory.glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True):
        # Skip backup / archive files
        if "backup" in fpath.stem.lower() or "archive" in fpath.stem.lower():
            continue
        try:
            wb = openpyxl.load_workbook(fpath, read_only=True, data_only=True)
            try:
                ws = wb.active
                rows = list(ws.iter_rows(values_only=True))
            finally:
                wb.close()

            if not rows or len(rows) < 2:
                continue

            headers = [str(h).strip().lower() if h else "" for h in rows[0]]
            tipo_col = next(
                (i for i, h in enumerate(headers) if "tipo de documento" in h),
                None,
            )
            if tipo_col is None:
                continue

            first_val = rows[1][tipo_col] if tipo_col < len(rows[1]) else None
            if first_val is None:
                continue

            tipo = str(first_val).strip().upper()
            if tipo == "WA":
                wa_files.append(fpath)
            elif tipo == "WE":
                we_files.append(fpath)
        except Exception:
            continue

    return wa_files, we_files


def load_allowlist(
    wa_path: str | Path | None = None,
    we_path: str | Path | None = None,
) -> "Allowlist":
    """Load WA then WE (campaign order). Missing file is skipped; WA first."""
    ordered: list[str] = []
    sources: list[str] = []
    seen: set[str] = set()

    for label, path in (("WA", wa_path), ("WE", we_path)):
        if path is None:
            continue
        p = Path(path)
        if not p.is_file():
            continue
        sources.append(label)
        for op in load_ops_from_xlsx(p):
            if op not in seen:
                seen.add(op)
                ordered.append(op)

    return Allowlist(ops=ordered, sources=tuple(sources))


class Allowlist:
    """Immutable membership set with WA∪WE ordered codes."""

    def __init__(self, ops: Iterable[str], sources: tuple[str, ...] = ()):
        cleaned: list[str] = []
        for o in ops:
            n = normalize_op(o)
            if n is not None:
                cleaned.append(n)
            else:
                s = str(o).strip()
                if s.isdigit():
                    cleaned.append(s)
        self._ops = cleaned
        self._set: set[str] = set(cleaned)
        self.sources = sources

    def __len__(self) -> int:
        return len(self._ops)

    def __iter__(self):
        return iter(self._ops)

    def contains(self, op: str | None) -> bool:
        """True only if normalized op is in WA∪WE."""
        if op is None:
            return False
        n = normalize_op(op)
        if n is None:
            raw = str(op).strip()
            return raw in self._set
        return n in self._set

    def as_list(self) -> list[str]:
        return list(self._ops)

    def as_set(self) -> set[str]:
        return set(self._set)
