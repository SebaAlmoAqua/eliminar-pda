# -*- coding: utf-8 -*-
# DEPRECATED — V1 inline-SVG renderer (English + run_id-day-bucketing).
#
# This is the V1 implementation of the `reporte-stats` capability, retained
# verbatim for ONE deprecation cycle as a hot-swap escape hatch. V2 replaces it
# inline in `reporte_stats.py` with: matplotlib Agg base64-PNG charts, full
# Spanish localization, `Fecha de creación` (Excel) + `Tipo de documento` as the
# source of truth for day-bucketing and WA/WE classification (V1 used the
# `run_id` date prefix + folder-name which lied — see SDD pivot obs #334).
#
# Invokable via: `python reporte_stats.py --renderer=svg` (delegates to this
# module's `main`). Or run standalone: `python reporte_stats_v1_svg.py`.
#
# SDD change: reporte-wa-we-matplotlib. V1 archived as commit 5d41e8c.
# V2 spec: sdd/reporte-wa-we-matplotlib/spec (obs #335).
#
# ===== BEGIN V1 VERBATIM IMPLEMENTATION (do not edit; frozen for one cycle) =====
"""reporte_stats.py — standalone demand-vs-throughput report aggregator.

Reads Proyecto ML audit JSONL (`logs/audit_*.jsonl`) and WA/WE Excel worklists
(`flujos/{fecha}/{WA,WE}.xlsx`) from scratch each invocation and emits a
self-contained HTML report (primary) and an Excel workbook (secondary), with a
mandatory dry-run caveat badge on every voided count.

Design notes (see SDD spec sdd/stats-wa-we/spec):
- Canonical day key = run_id date prefix (LOCAL Magallanes UTC-3, no DST), NOT
  ts_iso (UTC). run_id format: YYYYMMDD_HHMMSS.
- Dedup is LAST-status-wins per (run_id, op) for ops with a known (non-null)
  normalized op. op==null events have no identity → counted as raw tallies
  (skip_no_detail / stop), not deduped.
- `status == "ok"` is treated as VOIDED outcome (verified in
  bot/logging_audit.py: AuditEvent.status comment `# ok | skip | stop | voided`
  and reconstruct_summary routing {ok,voided} → voided bucket).
- Outputs are byte-stable across re-runs on unchanged inputs: no wall-clock
  timestamps, no random ids; Excel properties pinned; rows sorted deterministically.
"""
from __future__ import annotations

import argparse
import glob
import html
import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import openpyxl
import pandas as pd

try:  # allow `from reporte_stats import ...` and `from normalize_op import ...`
    from normalize_op import normalize_op
except ImportError:  # pragma: no cover - when imported as package
    from .normalize_op import normalize_op

__all__ = [
    "read_audit_events",
    "read_demand",
    "final_status_per_op",
    "day_bucket_from_run_id",
    "build_daily_table",
    "rollup_weekly",
    "rollup_monthly",
    "render_html",
    "render_excel",
    "main",
]

# ---------------------------------------------------------------------------
# Status / reason semantics. Verified against bot/logging_audit.py and the real
# audit_*.jsonl files (see SDD explore obs #234).
# ---------------------------------------------------------------------------
# `ok` == voided outcome (logging_audit.py:50 comment + reconstruct_summary:147).
VOIDED_STATUS = frozenset({"ok", "voided"})
SKIP_STATUS = frozenset({"skip"})
STOP_STATUS = frozenset({"stop"})
KNOWN_STATUSES = VOIDED_STATUS | SKIP_STATUS | STOP_STATUS

# Lifecycle bookkeeping events — never counted as row outcome (logging_audit.py:114).
_LIFECYCLE_EVENTS = frozenset(
    {"run_start", "run_end", "reanchor_pause", "capture_fail", "action_error"}
)

# Known skip reasons. non_voidable: filtered by allowlist. no_detail: couldn't
# read the PDA code from SAP (op typically null). Anything else is "unreadable".
SKIP_NON_VOIDABLE = "non_voidable"
SKIP_NO_DETAIL = "no_detail"
KNOWN_SKIP_REASONS = frozenset({SKIP_NON_VOIDABLE, SKIP_NO_DETAIL})

# R12 — dry-run caveat badge text (functionally equivalent; honored verbatim).
DRY_RUN_BADGE = (
    "⚠️ Los conteos de voided pueden corresponder a modo dry-run "
    "(correr-dia.ps1 default --dry-run). Re-ejecutar con "
    "`correr-dia.ps1 -Live` para confirmar voids reales."
)

# Fixed Excel workbook timestamps (idempotency / R13 / Scenario 9).
_FIXED_TS = "2026-01-01T00:00:00Z"

# Daily table columns in fixed order (R4) + path_origin edge marker (R9).
DAILY_COLUMNS = [
    "fecha",
    "WA_demand",
    "WE_demand",
    "voided",
    "skip_non_voidable",
    "skip_no_detail",
    "skip_unreadable",
    "stopped",
    "runs_count",
    "first_run_id",
    "last_run_id",
    "final_state",
]


@dataclass
class UnknownValues:
    """Collected schema-drift values (R13, Scenario 6) — fail-open."""

    statuses: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def add_status(self, s: str) -> None:
        if s and s not in KNOWN_STATUSES and s not in self.statuses:
            self.statuses.append(s)

    def add_reason(self, r: str) -> None:
        if r and r not in self.reasons:
            self.reasons.append(r)

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "statuses": sorted(self.statuses),
            "reasons": sorted(self.reasons),
        }


# ---------------------------------------------------------------------------
# T2: audit JSONL reader
# ---------------------------------------------------------------------------
def _iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            # fail-open: skip malformed line, don't crash the whole report
            continue


@dataclass
class RunEvents:
    run_id: str
    events: list[dict[str, Any]]


def read_audit_events(
    logs_dir: str | os.PathLike[str], unknown: UnknownValues | None = None
) -> tuple[list[RunEvents], UnknownValues]:
    """Read all `audit_*.jsonl` under logs_dir, grouped by run_id (filename stem).

    The run_id is taken from the filename `audit_{run_id}.jsonl` (canonical,
    matches the YYYYMMDD_HHMMSS used for day bucketing). Returns one RunEvents
    per file, events in file order. Schema-drift statuses/reasons are collected
    into `unknown` (created if None) — fail-open, never crashes (R13).
    """
    logs = Path(logs_dir)
    if unknown is None:
        unknown = UnknownValues()
    runs: list[RunEvents] = []
    for f in sorted(glob.glob(str(logs / "audit_*.jsonl"))):
        p = Path(f)
        run_id = p.stem[len("audit_"):]  # audit_20260724_104251 -> 20260724_104251
        events = list(_iter_jsonl(p))
        # collect schema drift across all rows (fail-open)
        for e in events:
            st = (e.get("status") or "").lower()
            rs = e.get("reason")
            ev = (e.get("event") or "").lower()
            if st and st not in KNOWN_STATUSES and ev not in _LIFECYCLE_EVENTS:
                unknown.add_status(st)
            if rs and isinstance(rs, str):
                # only row-level reasons (skip/stop) drift; lifecycle reasons ignored
                if st in SKIP_STATUS or st in STOP_STATUS:
                    if rs not in KNOWN_SKIP_REASONS and rs not in {
                        "title_mismatch",
                        "unexpected_popup",
                        "abort",
                        "capture_required_fail",
                        "batch_size",
                    }:
                        unknown.add_reason(rs)
        runs.append(RunEvents(run_id=run_id, events=events))
    return runs, unknown


# ---------------------------------------------------------------------------
# T3: demand reader (WA/WE Excel worklists)
# ---------------------------------------------------------------------------
def _pda_col_index(headers: list[Any]) -> int:
    for i, h in enumerate(headers):
        if h is not None and "pda" in str(h).lower():
            return i
    return 1 if len(headers) > 1 else 0


def read_worklist_ops(path: Path) -> set[str]:
    """Distinct normalized PDA ops in one Excel workbook (R8)."""
    if not path.is_file():
        return set()
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if not rows:
        return set()
    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    col = _pda_col_index(headers)
    ops: set[str] = set()
    for r in rows[1:]:
        if not r or col >= len(r):
            continue
        n = normalize_op(r[col])
        if n is not None:
            ops.add(n)
    return ops


def read_demand(flujos_dir: str | os.PathLike[str], fecha: str) -> dict[str, set[str] | None]:
    """Read WA.xlsx / WE.xlsx demand sets for one fecha folder.

    Returns {"WA": set|None, "WE": set|None}. None when the workbook is absent
    (folder missing entirely handled by caller).
    """
    fd = Path(flujos_dir) / fecha
    out: dict[str, set[str] | None] = {"WA": None, "WE": None}
    for label, fname in (("WA", "WA.xlsx"), ("WE", "WE.xlsx")):
        p = fd / fname
        if p.is_file():
            out[label] = read_worklist_ops(p)
    return out


# ---------------------------------------------------------------------------
# T4: final_status_per_op — LAST-status-wins per (run_id, op)
# ---------------------------------------------------------------------------
# Outcome semantics per op final status:
VOIDED_OUTCOME = "voided"
SKIP_NV_OUTCOME = "skip_non_voidable"
SKIP_ND_OUTCOME = "skip_no_detail"
SKIP_UNREAD_OUTCOME = "skip_unreadable"
STOP_OUTCOME = "stopped"
_ROW_OUTCOMES = {
    VOIDED_OUTCOME, SKIP_NV_OUTCOME, SKIP_ND_OUTCOME,
    SKIP_UNREAD_OUTCOME, STOP_OUTCOME,
}


def _row_outcome(status: str, reason: str | None) -> str | None:
    """Map a single row-level (status, reason) to one outcome bucket.

    ok/voided -> voided; skip -> non_voidable|no_detail|unreadable by reason;
    stop -> stopped. Returns None for lifecycle events/lifecycle rows handled
    by the caller.
    """
    st = (status or "").lower()
    if st in VOIDED_STATUS:
        return VOIDED_OUTCOME
    if st in SKIP_STATUS:
        rs = (reason or "").lower()
        if rs == SKIP_NON_VOIDABLE:
            return SKIP_NV_OUTCOME
        if rs == SKIP_NO_DETAIL:
            return SKIP_ND_OUTCOME
        return SKIP_UNREAD_OUTCOME
    if st in STOP_STATUS:
        return STOP_OUTCOME
    return None


def final_status_per_op(events: list[dict[str, Any]]) -> tuple[dict[str, str], dict[str, int]]:
    """LAST-status-wins per KNOWN normalized op within one run.

    Returns:
        known_ops_outcome: {op_norm: final_outcome} for ops with a non-null
            normalized op. LAST-status wins (Scenario 2: skip then voided ->
            voided).
        null_tally: outcome -> count for rows where op is null/None (no
            identity to dedup). Typically skip_no_detail (Scenario 8) or
            stopped. voided never has null op.
    """
    last: dict[str, str] = {}
    null_tally: dict[str, int] = defaultdict(int)
    for e in events:
        ev = (e.get("event") or "").lower()
        if ev in _LIFECYCLE_EVENTS:
            continue
        st = e.get("status")
        st_s = (st or "").lower()
        if st_s not in KNOWN_STATUSES:
            continue  # unknown status — collected separately by reader; ignore here
        reason = e.get("reason")
        outcome = _row_outcome(st_s, reason)
        if outcome is None:
            continue
        op_raw = e.get("op")
        op_norm = normalize_op(op_raw)
        if op_norm is not None:
            last[op_norm] = outcome  # LAST wins (overwrites earlier row for same op)
        else:
            # op is null — only meaningful for skip_no_detail / stopped tallies.
            if outcome in (SKIP_ND_OUTCOME, STOP_OUTCOME, SKIP_UNREAD_OUTCOME):
                null_tally[outcome] += 1
    return last, null_tally


# ---------------------------------------------------------------------------
# T5: day_bucket_from_run_id
# ---------------------------------------------------------------------------
def day_bucket_from_run_id(run_id: str) -> str:
    """'20260724_104251' -> '2026-07-24' (LOCAL Magallanes UTC-3 canonical day).

    Uses the run_id date prefix, NOT ts_iso (UTC) — so an event whose ts_iso is
    just after midnight UTC but whose run_id is the previous LOCAL day counts
    under the local day (R6, Scenario 7).
    """
    prefix = (run_id or "")[:8]
    if len(prefix) == 8 and prefix.isdigit():
        return f"{prefix[0:4]}-{prefix[4:6]}-{prefix[6:8]}"
    # Fall back gracefully: best-effort iso-ish slice; reader still emits the row.
    return run_id or "unknown"


# ---------------------------------------------------------------------------
# T6: per-run aggregates -> daily table rows (R4) + join (T7) + edges (T8)
# ---------------------------------------------------------------------------
@dataclass
class DayAgg:
    fecha: str
    WA_demand: set[str] | None = None
    WE_demand: set[str] | None = None
    voided: set[str] = field(default_factory=set)
    skip_non_voidable: set[str] = field(default_factory=set)
    skip_unreadable: set[str] = field(default_factory=set)
    stopped: set[str] = field(default_factory=set)
    skip_no_detail: int = 0          # null-op event tally
    stopped_null: int = 0            # null-op stop tally
    skip_unreadable_null: int = 0    # null-op skip-unreadable tally
    runs: list[str] = field(default_factory=list)
    final_states: list[str] = field(default_factory=list)
    final_state: str = ""
    path_origin: str = ""


def _run_end_final_state(events: list[dict[str, Any]]) -> str:
    """final_state from the run_end event's `final_state` field, else 'unknown'."""
    for e in events:
        if (e.get("event") or "").lower() == "run_end":
            fs = e.get("final_state")
            if fs:
                return str(fs)
    return "unknown"


def build_daily_table(
    runs: list[RunEvents],
    flujos_dir: str | os.PathLike[str],
    unknown: UnknownValues | None = None,
) -> pd.DataFrame:
    """Build the daily aggregate table (R4 cols) with demand/throughput join,
    no_runs / orphan_run edges (R9) and op:null skip_no_detail non-join (R9c).
    """
    if unknown is None:
        unknown = UnknownValues()
    # group runs by fecha (run_id date prefix)
    by_day: dict[str, list[RunEvents]] = defaultdict(list)
    for r in runs:
        by_day[day_bucket_from_run_id(r.run_id)].append(r)

    # demand presence (which fecha folders exist) for edge detection
    flujos = Path(flujos_dir)
    flujos_dates: set[str] = set()
    if flujos.is_dir():
        for d in flujos.iterdir():
            if d.is_dir():
                flujos_dates.add(d.name)

    rows: list[dict[str, Any]] = []
    all_days = sorted(set(by_day.keys()) | flujos_dates)
    for fecha in all_days:
        has_audit = fecha in by_day
        has_flujos = fecha in flujos_dates
        if not has_audit and not has_flujos:
            continue  # R9(d) empty day -> NO row
        agg = DayAgg(fecha=fecha)
        if has_flujos:
            dem = read_demand(flujos_dir, fecha)
            agg.WA_demand = dem["WA"]
            agg.WE_demand = dem["WE"]
        day_runs = sorted(by_day.get(fecha, []), key=lambda r: r.run_id)
        for run in day_runs:
            agg.runs.append(run.run_id)
            agg.final_states.append(_run_end_final_state(run.events))
            last, null_tally = final_status_per_op(run.events)
            for op, outcome in last.items():
                if outcome == VOIDED_OUTCOME:
                    agg.voided.add(op)
                elif outcome == SKIP_NV_OUTCOME:
                    agg.skip_non_voidable.add(op)
                elif outcome == SKIP_ND_OUTCOME:
                    # known-op skip no_detail (rare) -> still skip_no_detail.
                    agg.skip_no_detail += 1
                elif outcome == SKIP_UNREAD_OUTCOME:
                    agg.skip_unreadable.add(op)
                elif outcome == STOP_OUTCOME:
                    agg.stopped.add(op)
            agg.skip_no_detail += null_tally.get(SKIP_ND_OUTCOME, 0)
            agg.stopped_null += null_tally.get(STOP_OUTCOME, 0)
            agg.skip_unreadable_null += null_tally.get(SKIP_UNREAD_OUTCOME, 0)
        # path_origin edge marker (R9)
        if has_audit and not has_flujos:
            agg.path_origin = "orphan_run"
        elif has_flujos and not has_audit:
            agg.path_origin = "no_runs"
        else:
            agg.path_origin = ""
        # final_state: derive — 'no_runs' edge first, else dominant last run_end
        if not has_audit:
            agg.final_state = "no_runs"
        elif agg.final_states:
            agg.final_state = agg.final_states[-1] or agg.final_state
        rows.append(_row_from_agg(agg))
    return pd.DataFrame(rows, columns=DAILY_COLUMNS)


def _row_from_agg(agg: DayAgg) -> dict[str, Any]:
    wa = len(agg.WA_demand) if agg.WA_demand is not None else None
    we = len(agg.WE_demand) if agg.WE_demand is not None else None
    stopped_total = len(agg.stopped) + agg.stopped_null
    skip_unread_total = len(agg.skip_unreadable) + agg.skip_unreadable_null
    runs_count = len(agg.runs)
    return {
        "fecha": agg.fecha,
        "WA_demand": wa,
        "WE_demand": we,
        "voided": len(agg.voided),
        "skip_non_voidable": len(agg.skip_non_voidable),
        "skip_no_detail": agg.skip_no_detail,
        "skip_unreadable": skip_unread_total,
        "stopped": stopped_total,
        "runs_count": runs_count,
        "first_run_id": (agg.runs[0] if agg.runs else ""),
        "last_run_id": (agg.runs[-1] if agg.runs else ""),
        "final_state": agg.final_state,
    }


# ---------------------------------------------------------------------------
# T9: rollups (weekly ISO-week, monthly calendar-month) — off daily table
# ---------------------------------------------------------------------------
def rollup_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    """ISO-week rollup off the daily table (R5). Always returns a frame even
    when empty (renderers handle 'sin datos')."""
    if daily.empty:
        cols = ["semana", "WA_demand", "WE_demand", "voided", "skip_non_voidable",
                "skip_no_detail", "skip_unreadable", "stopped", "runs_count"]
        return pd.DataFrame(columns=cols)
    d = daily.copy()
    d["fecha_dt"] = pd.to_datetime(d["fecha"], errors="coerce")
    iso = d["fecha_dt"].dt.isocalendar()
    d["semana"] = iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    agg_cols = ["WA_demand", "WE_demand", "voided", "skip_non_voidable",
                "skip_no_detail", "skip_unreadable", "stopped", "runs_count"]
    out = d.groupby("semana", sort=True)[agg_cols].sum(numeric_only=False).reset_index()
    return out[["semana"] + agg_cols]


def rollup_monthly(daily: pd.DataFrame) -> pd.DataFrame:
    """Calendar-month rollup off the daily table (R5)."""
    if daily.empty:
        cols = ["mes", "WA_demand", "WE_demand", "voided", "skip_non_voidable",
                "skip_no_detail", "skip_unreadable", "stopped", "runs_count"]
        return pd.DataFrame(columns=cols)
    d = daily.copy()
    d["fecha_dt"] = pd.to_datetime(d["fecha"], errors="coerce")
    d["mes"] = d["fecha_dt"].dt.strftime("%Y-%m")
    agg_cols = ["WA_demand", "WE_demand", "voided", "skip_non_voidable",
                "skip_no_detail", "skip_unreadable", "stopped", "runs_count"]
    out = d.groupby("mes", sort=True)[agg_cols].sum(numeric_only=False).reset_index()
    return out[["mes"] + agg_cols]


# ---------------------------------------------------------------------------
# T10: HTML renderer — self-contained, embedded CSS, inline-SVG bars (R10/R14)
# ---------------------------------------------------------------------------
_DRY_SHORT = "DRY-RUN: voided puede ser modo dry-run"

_DASH = "-" * 80

_CSS = """
*{box-sizing:border-box}
body{font-family:'Segoe UI',Tahoma,Arial,sans-serif;color:#1b1b1b;margin:0;background:#f4f6f8}
.wrap{max-width:1100px;margin:0 auto;padding:24px}
header h1{margin:0 0 4px;font-size:22px}
header .sub{color:#5b6770;font-size:13px}
.badge{display:block;background:#fff3cd;border:1px solid #ffc107;border-left:6px solid #e0a800;
  color:#664d03;padding:12px 16px;border-radius:6px;font-size:14px;font-weight:600;margin:16px 0 22px}
.badge span.lead{display:block;font-size:18px;margin-bottom:4px}
section{background:#fff;border:1px solid #e3e8ec;border-radius:8px;padding:16px 18px;margin:14px 0}
section h2{margin:0 0 12px;font-size:16px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid #d9dee3;padding:6px 9px;text-align:right}
th:first-child,td:first-child{text-align:left}
thead th{background:#eef2f5;font-weight:700}
tr:nth-child(even) td{background:#fafbfc}
.memo{font-size:12px;color:#5b6770;margin-top:10px}
.unknown{font-size:12px;background:#fdecea;border:1px solid #f5c2c0;padding:10px 14px;border-radius:6px}
.empty{font-style:italic;color:#8a949a}
svg .axis{stroke:#9aa3aa;stroke-width:1}
svg text{font-size:11px;fill:#3a434a}
"""


def _esc(s: Any) -> str:
    return html.escape("" if s is None else str(s))


def _fmt_cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and float(v).is_integer():
        return str(int(v))
    return _esc(v)


def _table_html(df: pd.DataFrame) -> str:
    """Render a frame as an HTML table; first column kept as-is (label col)."""
    if df is None or df.empty:
        return '<p class="empty">sin datos</p>'
    cols = list(df.columns)
    rows_html: list[str] = []
    for _, r in df.iterrows():
        cells = "".join(f"<td>{_fmt_cell(r[c])}</td>" for c in cols)
        rows_html.append(f"<tr>{cells}</tr>")
    head = "".join(f"<th>{_esc(c)}</th>" for c in cols)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows_html)}</tbody></table>"


def _svg_bars(daily: pd.DataFrame) -> str:
    """Pure-stdlib inline SVG bar chart: voided vs WA_demand per day.

    No external JS / no CDN — renders by double-click offline (R10). Multiple
    days stack horizontally; each day shows WA_demand vs voided bars.
    """
    if daily is None or daily.empty:
        return '<p class="empty">sin datos para graficar</p>'
    d = daily.copy()
    d["fecha_dt"] = pd.to_datetime(d["fecha"], errors="coerce")
    d = d.sort_values("fecha_dt")
    labels = d["fecha"].astype(str).tolist()
    wa = [int(v) if v is not None and not pd.isna(v) else 0 for v in d["WA_demand"].tolist()]
    voided = [int(v) for v in d["voided"].tolist()]
    we = [int(v) if v is not None and not pd.isna(v) else 0 for v in d["WE_demand"].tolist()]
    maxv = max([1] + wa + we + voided)
    n = len(labels)
    bar_w = 26
    gap = 18
    group_w = bar_w * 3 + 6
    width = max(640, n * group_w + n * gap + 60)
    height = 260
    plot_h = 180
    base_y = 40 + plot_h
    parts: list[str] = []
    parts.append(
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="Demanda vs voided por dia">'
    )
    parts.append(f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>')
    # axis baseline
    parts.append(f'<line class="axis" x1="48" y1="{base_y}" x2="{width-10}" y2="{base_y}"/>')
    # legend
    lx = width - 230
    for i, (lbl, col) in enumerate((("WA demanda", "#2f6fdb"), ("WE demanda", "#7aa8e0"),
                                     ("voided", "#cf3b3b"))):
        parts.append(f'<rect x="{lx}" y="{14}" width="12" height="12" fill="{col}"/>')
        parts.append(f'<text x="{lx+18}" y="{24}">{_esc(lbl)}</text>')
        lx += 76
    x = 56
    for i in range(n):
        # WA bar (blue)
        h_wa = int(wa[i] / maxv * plot_h)
        parts.append(f'<rect x="{x}" y="{base_y-h_wa}" width="{bar_w}" height="{h_wa}" fill="#2f6fdb"/>')
        parts.append(f'<text x="{x + bar_w/2}" y="{base_y+15}" text-anchor="middle">{_esc(labels[i][5:])}</text>')
        parts.append(f'<text x="{x + bar_w/2}" y="{base_y-h_wa-4}" text-anchor="middle">{wa[i]}</text>')
        # WE bar (lighter blue)
        h_we = int(we[i] / maxv * plot_h)
        xe = x + bar_w
        parts.append(f'<rect x="{xe}" y="{base_y-h_we}" width="{bar_w}" height="{h_we}" fill="#7aa8e0"/>')
        parts.append(f'<text x="{xe + bar_w/2}" y="{base_y-h_we-4}" text-anchor="middle">{we[i]}</text>')
        # voided bar (red)
        h_v = int(voided[i] / maxv * plot_h)
        xv = x + 2 * bar_w
        parts.append(f'<rect x="{xv}" y="{base_y-h_v}" width="{bar_w}" height="{h_v}" fill="#cf3b3b"/>')
        parts.append(f'<text x="{xv + bar_w/2}" y="{base_y-h_v-4}" text-anchor="middle">{voided[i]}</text>')
        x += group_w + gap
    parts.append("</svg>")
    return "".join(parts)


def render_html(
    daily: pd.DataFrame,
    weekly: pd.DataFrame,
    monthly: pd.DataFrame,
    unknown: UnknownValues,
    out_path: str | os.PathLike[str],
) -> None:
    """Write a self-contained, offline-renderable HTML report (R10/R12/R13)."""
    # The daily table rendered with fecha as first index column.
    daily_disp = daily.copy()
    rows_html = "".join(
        "<tr>" + "".join(f"<td>{_fmt_cell(r[c])}</td>" for c in daily_disp.columns) + "</tr>"
        for _, r in daily_disp.iterrows()
    )
    head = "".join(f"<th>{_esc(c)}</th>" for c in daily_disp.columns)
    daily_table = (f"<table><thead><tr>{head}</tr></thead><tbody>{rows_html}</tbody></table>"
                   if len(daily_disp) else '<p class="empty">sin datos</p>')
    weekly_html = _table_html(weekly)
    monthly_html = _table_html(monthly)
    chart_svg = _svg_bars(daily)
    uv = unknown.as_dict()
    unknown_html = ""
    if uv["statuses"] or uv["reasons"]:
        items = []
        if uv["statuses"]:
            items.append("status: " + ", ".join(_esc(s) for s in uv["statuses"]))
        if uv["reasons"]:
            items.append("reason: " + ", ".join(_esc(r) for r in uv["reasons"]))
        unknown_html = (
            '<section><h2>Valores desconocidos (schema drift)</h2>'
            '<div class="unknown">Detectados e ignorados (fail-open): '
            + "<br/>".join(items)
            + "</div></section>"
        )
    doc = (
        "<!doctype html><html lang='es'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
        "<title>Reporte demanda vs throughput (WA/WE)</title>"
        "<style>" + _CSS + "</style></head><body><div class='wrap'>"
        "<header><h1>Reporte demanda (WA/WE) vs throughput (voided)</h1>"
        "<div class='sub'>Agregador standalone · fuente: audit_*.jsonl + flujos/&#123;fecha&#125;/</div></header>"
        "<div class='badge' role='alert'><span class='lead'>" + _esc(_DRY_SHORT) + "</span>"
        + _esc(DRY_RUN_BADGE) + "</div>"
        "<section><h2>Gráfico demanda vs voided (por día)</h2>" + chart_svg + "</section>"
        "<section><h2>Diario</h2>" + daily_table + "</section>"
        "<section><h2>Semanal (ISO-week)</h2>" + weekly_html + "</section>"
        "<section><h2>Mensual (calendar-month)</h2>" + monthly_html + "</section>"
        + unknown_html +
        "<section><h2>Origen / Notas</h2><ul class='memo'>"
        "<li>Día canonical = prefijo de fecha de run_id (LOCAL Magallanes UTC-3), no ts_iso (UTC).</li>"
        "<li>Dedup LAST-status-wins por (run_id, op) — un op puede skip→voided en la misma corrida.</li>"
        "<li>status 'ok' se trata como voided (bot/logging_audit.py).</li>"
        "<li>op:null skip no_detail no es unible a la demanda (bucket skip_no_detail).</li>"
        "<li>Re-ejecutar sobre inputs iguales produce reportes byte-idénticos (sin timestamps de runtime).</li>"
        "</ul></section>"
        "</div></body></html>"
    )
    Path(out_path).write_text(doc, encoding="utf-8")


# ---------------------------------------------------------------------------
# T11: Excel renderer (openpyxl) — Diario/Semanal/Mensual/Origen-Notas (R11, R13)
# ---------------------------------------------------------------------------
def _daily_iter(df: pd.DataFrame):
    """Yield rows deterministically (fecha sorted)."""
    if df.empty:
        return
    d = df.sort_values("fecha", kind="stable")
    for _, r in d.iterrows():
        yield tuple(r[c] for c in DAILY_COLUMNS)


def _write_sheet(wb: openpyxl.Workbook, title: str, headers: list[str], rows: list[tuple]) -> None:
    ws = wb[title]
    # clear default content if any and rewrite deterministically
    ws.append(list(headers))
    for row in rows:
        ws.append(list(row))


def render_excel(
    daily: pd.DataFrame,
    weekly: pd.DataFrame,
    monthly: pd.DataFrame,
    unknown: UnknownValues,
    out_path: str | os.PathLike[str],
) -> None:
    """Write Excel workbook with sheets Diario/Semanal/Mensual/Origen-Notas (R11).

    Idempotency (R13/Scenario 9): workbook properties pinned to fixed timestamps,
    sheets written in fixed order, rows sorted deterministically, no volatile
    formulas (=NOW()). Re-runs on identical inputs produce byte-stable bytes.
    """
    wb = openpyxl.Workbook()
    # Sheet order fixed: Diario, Semanal, Mensual, Origen-Notas
    ws_diario = wb.active
    ws_diario.title = "Diario"
    ws_sem = wb.create_sheet("Semanal")
    ws_men = wb.create_sheet("Mensual")
    ws_notas = wb.create_sheet("Origen-Notas")

    # Diario — dry-run badge on first row, then data
    ws_diario.append([DRY_RUN_BADGE] + [""] * (len(DAILY_COLUMNS) - 1))
    _write_sheet(wb, "Diario", DAILY_COLUMNS, list(_daily_iter(daily)))

    sem_headers = list(weekly.columns) if not weekly.empty else ["semana"]
    sem_rows = ([tuple(r[c] for c in sem_headers) for _, r in weekly.sort_values("semana").iterrows()]
                if not weekly.empty else [])
    _write_sheet(wb, "Semanal", sem_headers, sem_rows)

    men_headers = list(monthly.columns) if not monthly.empty else ["mes"]
    men_rows = ([tuple(r[c] for c in men_headers) for _, r in monthly.sort_values("mes").iterrows()]
                if not monthly.empty else [])
    _write_sheet(wb, "Mensual", men_headers, men_rows)

    # Origen-Notas — sources + caveats; dry-run badge present here too.
    notas_rows = [
        ("badge_dry_run", DRY_RUN_BADGE),
        ("fuente_logs", "logs/audit_*.jsonl (24 archivos / día — lectura por scratch)"),
        ("fuente_flujos", "flujos/{fecha}/{WA,WE}.xlsx"),
        ("dia_canonico", "prefijo de run_id YYYYMMDD (LOCAL Magallanes UTC-3, no DST)"),
        ("dedup", "LAST-status-wins por (run_id, op): skip→voided en misma corrida = voided"),
        ("status_ok", "status='ok' tratado como voided (bot/logging_audit.py)"),
        ("op_null", "skip op:null + reason no_detail → bucket skip_no_detail (no unible a demanda)"),
        ("idempotencia", "sin timestamps/volatile; re-ejecución produce bytes idénticos"),
    ]
    uv = unknown.as_dict()
    if uv["statuses"]:
        notas_rows.append(("unknown_statuses", ", ".join(uv["statuses"])))
    if uv["reasons"]:
        notas_rows.append(("unknown_reasons", ", ".join(uv["reasons"])))
    _write_sheet(wb, "Origen-Notas", ["clave", "valor"], notas_rows)

    # Pin workbook datetime properties for idempotency. Must be tz-naive
    # datetime objects (openpyxl rejects tz-aware and silently falls back to
    # datetime.now(), breaking byte-stability across re-runs).
    import datetime as _dt
    _fixed_dt = _dt.datetime(2026, 1, 1, 0, 0, 0)
    wb.properties.created = _fixed_dt
    wb.properties.modified = _fixed_dt
    wb.properties.lastPrinted = None
    # Force no calcChain / volatile: save with calcMode default (manual not needed
    # since no formulas). Write rows in fixed order above.
    wb.save(out_path)
    # openpyxl's writer/excel.py forcibly sets `workbook.properties.modified =
    # datetime.now()` at save time, so the saved core.xml carries a wall-clock
    # timestamp that breaks byte-stability across re-runs. Patch it back to a
    # fixed string (all other zip entries are stable byte-identical already).
    _patch_core_xml(out_path)


# ---------------------------------------------------------------------------
# T13 — openpyxl patches `docProps/core.xml::modified` to now() at save; we
# rewrite that single zip entry to a fixed value so re-runs are byte-identical.
# ---------------------------------------------------------------------------
_FIXED_CORE_XML = (
    '<cp:coreProperties '
    'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties">'
    '<dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">reporte-stats</dc:creator>'
    '<dcterms:created xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="dcterms:W3CDTF">'
    '2026-01-01T00:00:00Z</dcterms:created>'
    '<dcterms:modified xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="dcterms:W3CDTF">'
    '2026-01-01T00:00:00Z</dcterms:modified>'
    '</cp:coreProperties>'
)


def _patch_core_xml(path: str | os.PathLike[str]) -> None:
    """Rewrite docProps/core.xml + normalize every entry's DOS timestamp to a
    fixed value so re-runs are byte-identical (R13/Scenario 9). openpyxl sets
    per-entry mtime AND core.xml::modified to now() at save; we override both.
    """
    import shutil
    import zipfile
    src = Path(path)
    tmp = src.with_suffix(".xlsx.tmp")
    fixed_dos = (2026, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(
        tmp, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            item.date_time = fixed_dos
            data = zin.read(item.filename)
            if item.filename == "docProps/core.xml":
                data = _FIXED_CORE_XML.encode("utf-8")
            zout.writestr(item, data)
    shutil.move(str(tmp), str(src))


# ---------------------------------------------------------------------------
# T16 / main glue
# ---------------------------------------------------------------------------
def _default_out_dir() -> str:
    # script lives in Proyecto ML/reporte-stats/ — outputs next to it.
    return os.path.dirname(os.path.abspath(__file__))


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    here = os.path.dirname(os.path.abspath(__file__))
    proj_root = os.path.dirname(here)
    ap = argparse.ArgumentParser(
        prog="reporte_stats",
        description="Reporte demanda (WA/WE) vs throughput (voided) — HTML primary + Excel.",
    )
    ap.add_argument("--logs-dir", default=os.path.join(proj_root, "logs"),
                    help="Dir with audit_*.jsonl (default: ../logs)")
    ap.add_argument("--flujos-dir", default=os.path.join(proj_root, "flujos"),
                    help="Dir with {fecha}/{WA,WE}.xlsx (default: ../flujos)")
    ap.add_argument("--out-dir", default=here, help="Output dir (default: this dir)")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    unknown = UnknownValues()
    runs, unknown = read_audit_events(args.logs_dir, unknown)
    daily = build_daily_table(runs, args.flujos_dir, unknown)
    weekly = rollup_weekly(daily)
    monthly = rollup_monthly(daily)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "reporte.html"
    xlsx_path = out_dir / "reporte.xlsx"
    render_html(daily, weekly, monthly, unknown, html_path)
    render_excel(daily, weekly, monthly, unknown, xlsx_path)
    # One-line stdout summary (R15). Pick today's (last) row deterministically.
    if not daily.empty:
        today_row = daily.sort_values("fecha").iloc[-1]
        wa = int(today_row["WA_demand"]) if today_row["WA_demand"] is not None and not pd.isna(today_row["WA_demand"]) else 0
        we = int(today_row["WE_demand"]) if today_row["WE_demand"] is not None and not pd.isna(today_row["WE_demand"]) else 0
        sk = (int(today_row["skip_non_voidable"] or 0) + int(today_row["skip_no_detail"] or 0)
              + int(today_row["skip_unreadable"] or 0))
        print(f"[stats] {today_row['fecha']}: WA={wa} WE={we} "
              f"voided={int(today_row['voided'])} skipped={sk} -> reporte.html")
    else:
        print("[stats] sin datos para reportar")
    return 0


if __name__ == "__main__":
    sys.exit(main())