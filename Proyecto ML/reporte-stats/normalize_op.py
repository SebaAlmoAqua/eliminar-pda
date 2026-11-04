# -*- coding: utf-8 -*-
"""normalize_op — copied verbatim from bot/controller/allowlist.py:18.

Rationale: the reporte-stats script runs standalone from this package directory
(`python reporte_stats.py`); the `bot` package lives one level up and is NOT on
sys.path in that invocation, so importing `bot.controller.allowlist` would
require a fragile sys.path hack. We instead copy the single pure function
verbatim (same behavior, same tests) and cite the source. If the original
contract changes, update here in lockstep.
"""
from __future__ import annotations

__all__ = ["normalize_op"]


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