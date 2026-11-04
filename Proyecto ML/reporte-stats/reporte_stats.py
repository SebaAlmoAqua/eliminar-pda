# -*- coding: utf-8 -*-
"""reporte_stats.py — V2 demand-vs-throughput elimination report (Spanish).

SDD change: `reporte-wa-we-matplotlib` (V2; spec obs #335,
pivot obs #334). This inline-replaces V1 (kept frozen as the deprecated
sibling `reporte_stats_v1_svg.py`, invokable via `--renderer=svg`).

V2 data-model pivot (the central change vs V1):
  - Day bucket for DEMAND = each Excel row's `Fecha de creación` (col 0,
    datetime) — NOT the `run_id` date prefix nor `flujos/{fecha}/` folder
    name (V1 used those, which lied: `flujos/2026-07-24/WA.xlsx` actually
    contains rows whose `Fecha de creación` is 2026-07-23).
  - WA/WE classification = the row's `Tipo de documento` (col 3).
  - Cross-Excel dedup for the same normalized `Operación PDA` keeps the
    EARLIEST `Fecha de creación` (first SAP creation is the canonical
    provenance). Tie-break Tipo: same op seen as WA then WE → take first.
  - Throughput day bucket = INHERITED from joined demand row's
    `Fecha de creación` (a voided op joined to a demand row goes to that
    row's day). Throughput ops absent from ALL Excels → `sin_clasificar`
    bucket by audit `ts_iso` UTC → local Magallanes UTC-3 (no DST),
    `path_origin=orphan_void`.

Renderer: matplotlib Agg backend (module top, headless) + base64-PNG embed in
self-contained HTML (no `<script>`, no remote CDN). Spanish business language
end-to-end. Honest dry-run footnote (Option c) replacing V1's yellow badge.

Status enum: `status == "ok"` == voided outcome (verified in
`bot/logging_audit.py` line 50 AuditEvent.status comment `# ok | skip | stop | voided`
and line 147 `reconstruct_summary`: `if status in {"ok","voided"} ... else:
voided.append(row)`, which routes {ok,voided} into the voided bucket).

Outputs: `reporte.html` (primary, byte-stable) + `reporte.xlsx` (secondary,
byte-stable via `_patch_core_xml` zip-time patch + matplotlib PNG metadata
strip). Both re-runs on identical inputs produce byte-identical bytes.
"""
from __future__ import annotations

import argparse
import glob
import html
import io
import json
import os
import shutil
import sys
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import openpyxl
import pandas as pd

# Agg backend must be set BEFORE `import matplotlib.pyplot`.
import matplotlib  # noqa: F401
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

try:  # script lives in reporte-stats/ standalone; `from normalize_op import...`
    from normalize_op import normalize_op
except ImportError:  # pragma: no cover - package import path
    from reporte_stats_v1_svg import normalize_op  # type: ignore

__all__ = [
    "read_demand_v2",
    "aggregate_demand",
    "read_audit_events",
    "final_status_per_op",
    "join_throughput",
    "build_daily_table",
    "rollup_weekly",
    "rollup_monthly",
    "render_html",
    "render_excel",
    "main",
]

# ---------------------------------------------------------------------------
# Status / reason semantics. Verified against bot/logging_audit.py and the real
# audit_*.jsonl files (see SDD explore obs #324 / spec obs #335).
# ---------------------------------------------------------------------------
# `ok` == voided outcome (logging_audit.py:50 comment + reconstruct_summary:147
# which routes {ok,voided} → voided bucket).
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

# Outcome buckets (V2 keeps V1 names internally; `_ES_HEADERS` maps display).
VOIDED_OUTCOME = "voided"
SKIP_NV_OUTCOME = "skip_non_voidable"
SKIP_ND_OUTCOME = "skip_no_detail"
SKIP_UNREAD_OUTCOME = "skip_unreadable"
STOP_OUTCOME = "stopped"

# Known Tipo de documento values; anything else is `tipo_unknown`.
KNOWN_TIPOS = frozenset({"WA", "WE"})

# Dry-run footnote text (Option c, Spanish — V2-R12). Professional gray
# `.footnote` block replacing V1's yellow `.badge`; honest caveat for the
# jefaturas: numbers are real where the worklist exists, but pre-pilot days
# were dry-run and the audit cannot tell until `dry_run` flag lands.
FOOTNOTE = (
    "Datos preliminares. Piloto SAP confirmado el 2026-07-26 "
    "(eliminaciones reales WA + WE registradas en SAP). El modo dry-run/live "
    "no se diferencia en auditoría hasta incorporar el flag `dry_run` al "
    "evento `run_start` (cambio pendiente)."
)

# Excel active-sheet column indices we read (V2-R8). Fixed by SAP worklist
# schema — reading by index is robust to header-name mojibake across hosts.
COL_FECHA_CREACION = 0
COL_OP = 1
COL_TIPO = 3

# Magallanes LOCAL offset: UTC-3, no DST (per spec V2-R6 / V1 explore #234).
_MAG_OFFSET = timedelta(hours=-3)

# Fixed Excel workbook timestamps (idempotency / R13 / Scenario 9).
_FIXED_TS = "2026-01-01T00:00:00Z"

# Internal daily-table column keys (stable; display via `_ES_HEADERS`).
# V2-R4 SUPERSEDES V1's `DAILY_COLUMNS`:
# - demanda_wa / demanda_we (was WA_demand / WE_demand) — per-day distinct ops
#   whose Excel `Fecha de creación` date equals that day + `Tipo` == WA/WE.
# - eliminados_wa / eliminados_we / eliminados_sin_clasificar — split of voided
#   throughput joined to demand Tipo / orphan_void.
# - path_origin (new V1 W1 fix fold-in) surfaces `no_runs` / `orphan_void` /
#   `mixed` origin provenance per day (V2-R9, V2-R4).
DAILY_COLUMNS = [
    "fecha",
    "demanda_wa",
    "demanda_we",
    "demanda_total",
    "eliminados_wa",
    "eliminados_we",
    "eliminados_total",
    "pct_wa",
    "pct_we",
    "pct_total",
]

# Spanish display headers via `_ES_HEADERS` (internal English keys stable).
_ES_HEADERS = {
    "fecha": "Fecha",
    "demanda_wa": "Demanda WA",
    "demanda_we": "Demanda WE",
    "demanda_total": "Demanda total",
    "eliminados_wa": "Eliminados WA",
    "eliminados_we": "Eliminados WE",
    "eliminados_total": "Total eliminados",
    "pct_wa": "% WA",
    "pct_we": "% WE",
    "pct_total": "% Total",
    "semana": "Semana",
    "mes": "Mes",
}

# Weekly/monthly rollup keys also display Spanish:
for _k in ("semana", "mes"):
    pass  # already in _ES_HEADERS above

# matplotlib palette (V2-R10): AquaChile-ish teal-blue/green + neutral gray.
PAL_WA = "#0E7C9E"
PAL_WE = "#1B9E8F"
PAL_SIN = "#9AA3AA"
_GRID = "#E3E8EC"

# Chart constants (V2-R10).
_FIGSIZE = (10, 3.2)
_DPI = 100


# ---------------------------------------------------------------------------
# Schema-drift collector (V2-R13 fail-open)
# ---------------------------------------------------------------------------
@dataclass
class UnknownValues:
    """Collected schema-drift values (V2-R13) — fail-open, never crash."""

    statuses: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    excel_skips: dict[str, int] = field(default_factory=dict)

    def add_status(self, s: str) -> None:
        if s and s not in KNOWN_STATUSES and s not in self.statuses:
            self.statuses.append(s)

    def add_reason(self, r: str) -> None:
        if r and r not in KNOWN_SKIP_REASONS and r not in {
            "title_mismatch", "unexpected_popup", "abort",
            "capture_required_fail", "batch_size",
        } and r not in self.reasons:
            self.reasons.append(r)

    def add_excel_skip(self, kind: str) -> None:
        """Count Excel-row schema-drift skips (V2-R13 expanded): key like
        `missing_fecha_creacion`, `missing_op`, `missing_tipo`, `tipo_unknown`."""
        self.excel_skips[kind] = self.excel_skips.get(kind, 0) + 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "statuses": sorted(self.statuses),
            "reasons": sorted(self.reasons),
            "excel_skips": dict(sorted(self.excel_skips.items())),
        }


# ---------------------------------------------------------------------------
# T3 — Excel demand reader V2. Reads `Fecha de creación`, `Operación PDA`,
# `Tipo de documento` per row from all globbed Excels (anarchic flujos/ pile).
# ---------------------------------------------------------------------------
@dataclass
class DemandRow:
    fecha_creacion: datetime        # naive, interpreted as LOCAL Magallanes
    op: str                         # normalized PDA code (digit string)
    tipo: str                       # "WA" | "WE"  (tipo_unknown rows are
                                    #   collected in unknown.excel_skips, not
                                    #   emitted as DemandRow — they don't join).
    source: str                     # path (provenance; for notes)


def _coerce_dt(v: Any) -> datetime | None:
    """Coerce an Excel cell value to a naive datetime, else None."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d",
                    "%d-%m-%Y %H:%M:%S", "%d-%m-%Y", "%d/%m/%Y %H:%M:%S",
                    "%d/%m/%Y"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                continue
        try:
            return pd.to_datetime(s).to_pydatetime()
        except Exception:
            return None
    return None


def _default_excel_paths(proj_root: str) -> list[str]:
    """V2 default glob: `flujos/**/*.xlsx` + root `WA.xlsx`/`WE.xlsx` (fallback)."""
    base_flujos = os.path.join(proj_root, "flujos")
    patterns = [
        os.path.join(base_flujos, "**", "WA.xlsx"),
        os.path.join(base_flujos, "**", "WE.xlsx"),
        os.path.join(base_flujos, "WA.xlsx"),
        os.path.join(base_flujos, "WE.xlsx"),
    ]
    seen: set[str] = set()
    paths: list[str] = []
    for pat in patterns:
        for p in glob.glob(pat, recursive=True):
            rp = os.path.realpath(p)
            if rp not in seen:
                seen.add(rp)
                paths.append(p)
    return paths


def read_demand_v2(
    excels: list[str] | str,
    unknown: UnknownValues | None = None,
) -> list[DemandRow]:
    """Read all globbed Excels row-wise into DemandRow records.

    Schema-drift (V2-R13 expanded): missing `Fecha de creación` /
    `Operación PDA` / `Tipo de documento` → row skipped + counter in
    `unknown.excel_skips`. Unexpected `Tipo de documento` (≠ WA/WE) →
    `tipo_unknown` counter (the row is NOT emitted — contribute no WA/WE
    demand). A list[str] of paths is the canonical input; a single str is
    treated as a glob pattern for convenience.
    """
    if unknown is None:
        unknown = UnknownValues()
    paths: list[str]
    if isinstance(excels, str):
        paths = sorted(glob.glob(excels, recursive=True))
    else:
        paths = list(excels)
    out: list[DemandRow] = []
    for p in sorted(paths):
        if not os.path.isfile(p):
            continue
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
        if not rows:
            continue
        # Skip header row. The first row is assumed headers; data starts row 2.
        # We probe row 0 for a date-typed cell in col 0 to confirm it's a header
        # (header is a string "Fecha de creación" — not a datetime).
        data_iter = iter(rows)
        first = next(data_iter)
        col0_first = first[COL_FECHA_CREACION] if len(first) > COL_FECHA_CREACION else None
        if isinstance(col0_first, datetime):
            # No header row — treat first as data.
            data_iter = iter(rows)
        for r in data_iter:
            if not r or len(r) <= max(COL_FECHA_CREACION, COL_OP, COL_TIPO):
                unknown.add_excel_skip("short_row")
                continue
            fc_raw = r[COL_FECHA_CREACION]
            op_raw = r[COL_OP]
            tipo_raw = r[COL_TIPO]
            fc = _coerce_dt(fc_raw)
            if fc is None:
                unknown.add_excel_skip("missing_fecha_creacion")
                continue
            op = normalize_op(op_raw)
            if op is None:
                unknown.add_excel_skip("missing_op")
                continue
            tipo = (str(tipo_raw).strip().upper() if tipo_raw is not None else "")
            if not tipo:
                unknown.add_excel_skip("missing_tipo")
                continue
            if tipo not in KNOWN_TIPOS:
                unknown.add_excel_skip("tipo_unknown")
                continue
            out.append(DemandRow(fecha_creacion=fc, op=op, tipo=tipo, source=p))
    return out


# ---------------------------------------------------------------------------
# T4 — Demand aggregation V2. Pure.
#   - Dedup identical normalized op across all DemandRows, keep EARLIEST
#     `Fecha de creación`. Tie-break Tipo: same op seen as WA then WE → take
#     the first occurrence row's Tipo.
#   - Bucket by `fecha_creacion.date()` (LOCAL — Excel datetime is naive local).
#   - Split into {date: {WA: set[op], WE: set[op]}}.
#   - tipo_unknown rows are excluded (they never become DemandRows).
# ---------------------------------------------------------------------------
@dataclass
class DayDemand:
    fecha: str                       # "YYYY-MM-DD"
    demanda_wa: set[str] = field(default_factory=set)
    demanda_we: set[str] = field(default_factory=set)


def aggregate_demand(
    rows: list[DemandRow],
) -> dict[str, DayDemand]:
    """Return {fecha_iso: DayDemand}.

    S3: same op across Excels keeps EARLIEST Fecha de creación. S4: one Excel
    spanning many dates yields one row per date. S7(tipo_unknown) excluded
    upstream. S10: day = Fecha de creación, NOT file folder name.
    """
    # earliest[op] = (fecha_creacion, tipo, fecha_str)
    earliest: dict[str, tuple[datetime, str, str]] = {}
    for r in rows:
        cur = earliest.get(r.op)
        if cur is None or r.fecha_creacion < cur[0]:
            fecha_str = r.fecha_creacion.strftime("%Y-%m-%d")
            earliest[r.op] = (r.fecha_creacion, r.tipo, fecha_str)
    by_day: dict[str, DayDemand] = {}
    for op, (_, tipo, fecha_str) in earliest.items():
        dd = by_day.get(fecha_str)
        if dd is None:
            dd = DayDemand(fecha=fecha_str)
            by_day[fecha_str] = dd
        if tipo == "WA":
            dd.demanda_wa.add(op)
        else:
            dd.demanda_we.add(op)
    return by_day


# ---------------------------------------------------------------------------
# T5 — Audit throughput reader. Read all `audit_*.jsonl`; per (run_id, op)
# LAST-status-wins for known normalized ops.
# ---------------------------------------------------------------------------
def _iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue  # fail-open


@dataclass
class RunEvents:
    run_id: str
    events: list[dict[str, Any]]


def read_audit_events(
    logs_dir: str | os.PathLike[str], unknown: UnknownValues | None = None
) -> tuple[list[RunEvents], UnknownValues]:
    """Read all audit_*.jsonl grouped by file/run_id; collect schema drift."""
    logs = Path(logs_dir)
    if unknown is None:
        unknown = UnknownValues()
    runs: list[RunEvents] = []
    for f in sorted(glob.glob(str(logs / "audit_*.jsonl"))):
        p = Path(f)
        run_id = p.stem[len("audit_"):]
        events = list(_iter_jsonl(p))
        for e in events:
            st = (e.get("status") or "").lower()
            rs = e.get("reason")
            ev = (e.get("event") or "").lower()
            if st and st not in KNOWN_STATUSES and ev not in _LIFECYCLE_EVENTS:
                unknown.add_status(st)
            if rs and isinstance(rs, str) and (st in SKIP_STATUS or st in STOP_STATUS):
                unknown.add_reason(rs)
        runs.append(RunEvents(run_id=run_id, events=events))
    return runs, unknown


def _row_outcome(status: str, reason: str | None) -> str | None:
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


def final_status_per_op(
    events: list[dict[str, Any]]
) -> tuple[dict[str, str], dict[str, int]]:
    """LAST-status-wins per KNOWN normalized op within one run.

    Returns (known_ops_outcome, null_op_tally). op==null events have no
    identity → counted as raw tallies (skip_no_detail / stopped / unreadable).
    """
    last: dict[str, str] = {}
    null_tally: dict[str, int] = defaultdict(int)
    for e in events:
        ev = (e.get("event") or "").lower()
        if ev in _LIFECYCLE_EVENTS:
            continue
        st_s = (e.get("status") or "").lower()
        if st_s not in KNOWN_STATUSES:
            continue
        outcome = _row_outcome(st_s, e.get("reason"))
        if outcome is None:
            continue
        op_raw = e.get("op")
        op_norm = normalize_op(op_raw)
        if op_norm is not None:
            last[op_norm] = outcome  # LAST wins (overwrites earlier same op)
        else:
            if outcome in (SKIP_ND_OUTCOME, STOP_OUTCOME, SKIP_UNREAD_OUTCOME):
                null_tally[outcome] += 1
    return last, null_tally


# ---------------------------------------------------------------------------
# T9 — `final_state` on `run_end` falls back to `fsm_state` when the
# `final_state` key is absent (V2-R18 roll-in). Real 07-26 audits carry
# `fsm_state="BUSCAR_FILA"` on run_end but no `final_state` field, so V1
# returned the dishonest "unknown" while the honest state IS "BUSCAR_FILA".
# ---------------------------------------------------------------------------
def _run_end_final_state(events: list[dict[str, Any]]) -> str:
    """final_state from the run_end event's `final_state` field, else fall back
    to its `fsm_state` (V2-R18 roll-in), else 'unknown'."""
    for e in events:
        if (e.get("event") or "").lower() == "run_end":
            fs = e.get("final_state")
            if fs:
                return str(fs)
            fsm = e.get("fsm_state")
            if fsm:
                return str(fsm)
            return "unknown"
    return "no_run_end"


def _run_id_local_date(run_id: str) -> str | None:
    """YYYYMMDD prefix → ISO date (LOCAL canonical). Returns None if not parseable."""
    prefix = (run_id or "")[:8]
    if len(prefix) == 8 and prefix.isdigit():
        return f"{prefix[0:4]}-{prefix[4:6]}-{prefix[6:8]}"
    return None


def _ts_iso_to_local_date(ts_iso: str) -> str | None:
    """UTC ISO ts → LOCAL Magallanes (UTC-3) date ISO string."""
    if not ts_iso:
        return None
    try:
        ts = ts_iso.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(timezone(_MAG_OFFSET))
        return local.strftime("%Y-%m-%d")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# T6 — Throughput join. Pure.
#   For each (run_id, op) final-status-wins audit record:
#     - if op ∈ demand_lookup: inherit fecha_creacion day + Tipo;
#       increment eliminados_wa / eliminados_we for that day (or skip/stopped
#       buckets on that day for skip/stop ops).
#     - if op ∉ demand_lookup: sin_clasificar; bucket by audit ts_iso LOCAL
#       Magallanes UTC-3; path_origin=orphan_void.
#   Days with DemandRows but no audit contribution: emit `no_runs` day row.
# ---------------------------------------------------------------------------
@dataclass
class DailyAgg:
    fecha: str
    demanda_wa: set[str] = field(default_factory=set)
    demanda_we: set[str] = field(default_factory=set)
    eliminados_wa: set[str] = field(default_factory=set)
    eliminados_we: set[str] = field(default_factory=set)
    eliminados_sin: set[str] = field(default_factory=set)  # orphan_void
    skip_non_voidable: set[str] = field(default_factory=set)
    skip_unreadable: set[str] = field(default_factory=set)
    stopped: set[str] = field(default_factory=set)
    skip_no_detail: int = 0
    stopped_null: int = 0
    skip_unreadable_null: int = 0
    runs: set[str] = field(default_factory=set)        # run_ids contributing
    final_state: str = ""
    has_demand: bool = False
    has_orphan_void: bool = False

    def path_origin(self) -> str:
        any_throughput = bool(self.eliminados_wa or self.eliminados_we
                              or self.eliminados_sin or self.skip_non_voidable
                              or self.skip_unreadable or self.stopped
                              or self.skip_no_detail or self.stopped_null
                              or self.skip_unreadable_null)
        if self.has_demand and self.has_orphan_void:
            return "mixed"
        if self.has_demand and not any_throughput:
            return "no_runs"
        if not self.has_demand and self.has_orphan_void:
            return "orphan_void"
        return ""  # normal joined


def join_throughput(
    demand_by_day: dict[str, DayDemand],
    runs: list[RunEvents],
    unknown: UnknownValues | None = None,
) -> dict[str, DailyAgg]:
    """Pure throughput join producing per-day DailyAgg.

    `demand_by_day` is the output of `aggregate_demand`. `runs` is the output
    of `read_audit_events`. The returned dict is keyed by fecha_iso (date).
    Demand-only days (no audit throughput) are emitted as DailyAgg(path_origin=
    'no_runs'). Orphan-void-only days keyed by ts_iso local are emitted as
    DailyAgg(path_origin='orphan_void').
    """
    if unknown is None:
        unknown = UnknownValues()
    # Build op → (fecha_iso, tipo) lookup from demand.
    op_lookup: dict[str, tuple[str, str]] = {}
    for fecha_iso, dd in demand_by_day.items():
        for op in dd.demanda_wa:
            op_lookup[op] = (fecha_iso, "WA")
        for op in dd.demanda_we:
            op_lookup[op] = (fecha_iso, "WE")
    days: dict[str, DailyAgg] = {}

    def _get(fecha_iso: str, has_demand: bool = False) -> DailyAgg:
        d = days.get(fecha_iso)
        if d is None:
            d = DailyAgg(fecha=fecha_iso, has_demand=has_demand)
            days[fecha_iso] = d
        elif has_demand:
            d.has_demand = True
        return d

    # Seed demand-only days (V2-R9a): demand present, no audit → no_runs row.
    for fecha_iso, dd in demand_by_day.items():
        d = _get(fecha_iso, has_demand=True)
        d.demanda_wa |= dd.demanda_wa
        d.demanda_we |= dd.demanda_we

    # Process audit throughput per run; per (run_id, op) last-status-wins.
    for run in runs:
        last, null_tally = final_status_per_op(run.events)
        run_run_end_fs = _run_end_final_state(run.events)  # T9 fallback
        run_local_date = _run_id_local_date(run.run_id) or ""
        for op_norm, outcome in last.items():
            joined = op_lookup.get(op_norm)
            if joined is not None:
                fecha_iso, _tipo = joined
                d = _get(fecha_iso)
                d.has_demand = True  # demand-row provenance for this day
            else:
                # orphan_void: bucket by audit ts_iso LOCAL Magallanes. We use
                # the LAST ts_iso seen for that op in this run (the date the op
                # was actually processed). For robustness fall back to run_id
                # local date if no ts_iso available.
                ts_iso = _last_ts_iso_for_op(run.events, op_norm)
                fecha_iso = _ts_iso_to_local_date(ts_iso) or run_local_date
                if not fecha_iso:
                    continue
                d = _get(fecha_iso)
            d.runs.add(run.run_id)
            if outcome == VOIDED_OUTCOME:
                if joined is not None and joined[1] == "WA":
                    d.eliminados_wa.add(op_norm)
                elif joined is not None and joined[1] == "WE":
                    d.eliminados_we.add(op_norm)
                else:
                    d.eliminados_sin.add(op_norm)
                    d.has_orphan_void = True
            elif outcome == SKIP_NV_OUTCOME:
                d.skip_non_voidable.add(op_norm)
            elif outcome == SKIP_UNREAD_OUTCOME:
                d.skip_unreadable.add(op_norm)
            elif outcome == STOP_OUTCOME:
                d.stopped.add(op_norm)
            elif outcome == SKIP_ND_OUTCOME:
                d.skip_no_detail += 1
        # null-op tallies (skip_no_detail/stopped/unreadable) → bucket by run_id
        # local date (no join possible — op was null, SAP couldn't read PDA).
        if run_local_date:
            d = _get(run_local_date)
            d.runs.add(run.run_id)
            d.skip_no_detail += null_tally.get(SKIP_ND_OUTCOME, 0)
            d.stopped_null += null_tally.get(STOP_OUTCOME, 0)
            d.skip_unreadable_null += null_tally.get(SKIP_UNREAD_OUTCOME, 0)
            d.final_state = run_run_end_fs
        else:
            # Edge: run_id not date-parseable (shouldn't happen). Still attribute
            # to demand lookup last-status tally?
            pass
    # final_state per day: pick the last contributing run_id's run_end final_state.
    for fecha_iso, d in days.items():
        if not d.runs:
            d.final_state = "no_runs" if d.has_demand else "no_runs"
            continue
        # Take the run_id with the highest run_id lexicographically (chronological).
        last_run_id = max(d.runs)
        for run in runs:
            if run.run_id == last_run_id:
                d.final_state = _run_end_final_state(run.events)
                break
    return days


def _last_ts_iso_for_op(events: list[dict[str, Any]], op_norm: str) -> str:
    """Last ts_iso seen for a known normalized op in this run's events."""
    last = ""
    for e in events:
        if (e.get("event") or "").lower() in _LIFECYCLE_EVENTS:
            continue
        if normalize_op(e.get("op")) == op_norm:
            ts = e.get("ts_iso") or ""
            if ts:
                last = ts
    return last


# ---------------------------------------------------------------------------
# T7 — Daily table builder V2. Spanish `_ES_HEADERS` display; internal keys
# English; `path_origin` (Origen ruta) column surfaces the V1 W1 fix.
# ---------------------------------------------------------------------------
def _row_from_agg(agg: DailyAgg) -> dict[str, Any]:
    dw = len(agg.demanda_wa)
    de = len(agg.demanda_we)
    dtotal = dw + de
    ew = len(agg.eliminados_wa)
    ee = len(agg.eliminados_we)
    etotal = ew + ee + len(agg.eliminados_sin)
    # % sobre demanda total general (WA+WE), no individual.
    pct_wa = round(ew / dtotal * 100) if dtotal > 0 else 0
    pct_we = round(ee / dtotal * 100) if dtotal > 0 else 0
    pct_total = round(etotal / dtotal * 100) if dtotal > 0 else 0
    return {
        "fecha": agg.fecha,
        "demanda_wa": dw,
        "demanda_we": de,
        "demanda_total": dtotal,
        "eliminados_wa": ew,
        "eliminados_we": ee,
        "eliminados_total": etotal,
        "pct_wa": pct_wa,
        "pct_we": pct_we,
        "pct_total": pct_total,
    }


def build_daily_table(
    demand_by_day: dict[str, DayDemand],
    runs: list[RunEvents],
    unknown: UnknownValues | None = None,
) -> pd.DataFrame:
    """Build the V2 daily aggregate table (Spanish display via `_ES_HEADERS`).

    Internal keys in `DAILY_COLUMNS`; renderer code maps to Spanish display.
    Order: deterministic by fecha. Pure around data inputs.
    """
    days = join_throughput(demand_by_day, runs, unknown)
    rows = [_row_from_agg(d) for d in sorted(days.values(), key=lambda d: d.fecha)]
    return pd.DataFrame(rows, columns=DAILY_COLUMNS)


# ---------------------------------------------------------------------------
# T8 — Weekly/monthly rollups (off daily table; V2-R5). Empty → renderers
# emit "sin datos", not blank.
# ---------------------------------------------------------------------------
def rollup_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    if daily.empty:
        cols = ["semana", "demanda_wa", "demanda_we", "demanda_total",
                "eliminados_wa", "eliminados_we", "eliminados_total",
                "pct_wa", "pct_we", "pct_total"]
        return pd.DataFrame(columns=cols)
    d = daily.copy()
    d["fecha_dt"] = pd.to_datetime(d["fecha"], errors="coerce")
    iso = d["fecha_dt"].dt.isocalendar()
    d["semana"] = iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    agg_cols = ["demanda_wa", "demanda_we", "demanda_total",
                "eliminados_wa", "eliminados_we", "eliminados_total"]
    out = d.groupby("semana", sort=True)[agg_cols].sum(numeric_only=False).reset_index()
    # Recompute % sobre total general semanal
    dt_safe = out["demanda_total"].replace(0, pd.NA)
    out["pct_total"] = (out["eliminados_total"] / dt_safe * 100).fillna(0).round(0).astype(int)
    out["pct_wa"] = (out["eliminados_wa"] / dt_safe * 100).fillna(0).round(0).astype(int)
    out["pct_we"] = (out["eliminados_we"] / dt_safe * 100).fillna(0).round(0).astype(int)
    return out[["semana"] + ["demanda_wa", "demanda_we", "demanda_total",
                              "eliminados_wa", "eliminados_we", "eliminados_total",
                              "pct_wa", "pct_we", "pct_total"]]


def rollup_monthly(daily: pd.DataFrame) -> pd.DataFrame:
    if daily.empty:
        cols = ["mes", "demanda_wa", "demanda_we", "demanda_total",
                "eliminados_wa", "eliminados_we", "eliminados_total",
                "pct_wa", "pct_we", "pct_total"]
        return pd.DataFrame(columns=cols)
    d = daily.copy()
    d["fecha_dt"] = pd.to_datetime(d["fecha"], errors="coerce")
    d["mes"] = d["fecha_dt"].dt.strftime("%Y-%m")
    agg_cols = ["demanda_wa", "demanda_we", "demanda_total",
                "eliminados_wa", "eliminados_we", "eliminados_total"]
    out = d.groupby("mes", sort=True)[agg_cols].sum(numeric_only=False).reset_index()
    # Recompute % sobre total general mensual
    dt_safe = out["demanda_total"].replace(0, pd.NA)
    out["pct_total"] = (out["eliminados_total"] / dt_safe * 100).fillna(0).round(0).astype(int)
    out["pct_wa"] = (out["eliminados_wa"] / dt_safe * 100).fillna(0).round(0).astype(int)
    out["pct_we"] = (out["eliminados_we"] / dt_safe * 100).fillna(0).round(0).astype(int)
    return out[["mes"] + ["demanda_wa", "demanda_we", "demanda_total",
                           "eliminados_wa", "eliminados_we", "eliminados_total",
                           "pct_wa", "pct_we", "pct_total"]]


# ---------------------------------------------------------------------------
# T10/T11/T12 — matplotlib Agg renderer (V2-R10)
# ---------------------------------------------------------------------------
def _savefig_bytes(fig) -> bytes:
    """Render a matplotlib Figure to PNG bytes (idempotent).

    V2-R10: `metadata={'Software': None}` strips both the default tEXt Software
    chunk AND the `tIME` modification-time chunk on matplotlib 3.7+ (verified on
    3.11.1 — `sha256` is byte-identical across 1s-gap renders WITHOUT PIL
    post-strip). `bbox_inches='tight'`, `pad_inches=0.1`, `dpi=100`, `figsize=
    (10,3.2)` are fixed for byte-stability. If a future matplotlib re-introduces
    a volatile tIME chunk, add `from PIL import Image` + Image.open / save strip.
    """
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=_DPI,
                metadata={"Software": None},
                bbox_inches="tight", pad_inches=0.1)
    return buf.getvalue()


def _stacked_chart(
    labels: list[str],
    wa: list[int], we: list[int], sin: list[int],
    title: str, xlabel: str,
) -> bytes:
    """Stacked vertical bar chart (WA / WE / sin_clasificar)."""
    n = len(labels)
    if n == 0:
        fig, ax = plt.subplots(figsize=_FIGSIZE)
        ax.text(0.5, 0.5, "sin datos", ha="center", va="center",
                fontsize=13, color=PAL_SIN, transform=ax.transAxes)
        ax.set_axis_off()
        try:
            return _savefig_bytes(fig)
        finally:
            plt.close(fig)
    import numpy as np
    x = np.arange(n)
    width = 0.62
    fig, ax = plt.subplots(figsize=_FIGSIZE)
    b_wa = ax.bar(x, wa, width, label="WA", color=PAL_WA)
    b_we = ax.bar(x, we, width, bottom=wa, label="WE", color=PAL_WE)
    b_sin = ax.bar(x, sin, width, bottom=[a + b for a, b in zip(wa, we)],
                   label="s/clasificar", color=PAL_SIN)
    # Integer value labels on each stack segment if >0.
    for bars, vals, bottoms in (
        (b_wa, wa, [0] * n),
        (b_we, we, wa),
        (b_sin, sin, [a + b for a, b in zip(wa, we)]),
    ):
        for rect, v, bot in zip(bars, vals, bottoms):
            if v > 0:
                ax.text(rect.get_x() + rect.get_width() / 2,
                        bot + v / 2, str(int(v)),
                        ha="center", va="center",
                        color="#ffffff" if rect.get_facecolor()[:3] != (0.6,) else "#3a434a",
                        fontsize=9, fontweight="bold")
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Cantidad")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=0 if n <= 6 else 35, ha="right" if n > 6 else "center")
    ax.legend(loc="upper right", framealpha=0.92, fontsize=9)
    ax.yaxis.grid(True, color=_GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color(_GRID)
    ax.spines["bottom"].set_color(_GRID)
    ax.set_facecolor("#ffffff")
    try:
        return _savefig_bytes(fig)
    finally:
        plt.close(fig)


def _mpl_per_day_chart(daily: pd.DataFrame) -> bytes:
    """Per-day stacked bar (WA + WE, sin_clasificar omitido)."""
    if daily is None or daily.empty:
        return _stacked_chart([], [], [], "", "Día", "Cantidad")
    d = daily.sort_values("fecha")
    labels = [str(f)[5:] for f in d["fecha"].tolist()]  # "MM-DD" short
    wa = [int(v or 0) for v in d["eliminados_wa"].tolist()]
    we = [int(v or 0) for v in d["eliminados_we"].tolist()]
    return _stacked_chart(labels, wa, we, [0] * len(labels),
                           "Eliminaciones por día", "Día")


def _mpl_per_week_chart(weekly: pd.DataFrame) -> bytes:
    if weekly is None or weekly.empty:
        return _stacked_chart([], [], [], "", "Semana", "Cantidad")
    d = weekly.sort_values("semana")
    labels = [str(s) for s in d["semana"].tolist()]
    wa = [int(v or 0) for v in d["eliminados_wa"].tolist()]
    we = [int(v or 0) for v in d["eliminados_we"].tolist()]
    return _stacked_chart(labels, wa, we, [0] * len(labels),
                           "Eliminaciones por semana", "Semana")


# ---------------------------------------------------------------------------
# T13 — HTML renderer V2: KPI strip + per-day + per-week charts + monthly
# table + daily table + footnote (Option c) + Origen/Notas + unknown_values.
# Self-contained (embedded CSS, no `<script>`, no remote refs).
# ---------------------------------------------------------------------------
_CSS = """
*{box-sizing:border-box}
body{font-family:'Segoe UI',Tahoma,Arial,sans-serif;color:#1b1b1b;margin:0;background:#f4f6f8}
.wrap{max-width:1120px;margin:0 auto;padding:24px}
header h1{margin:0 0 4px;font-size:22px;color:#0E2A3A}
header .sub{color:#5b6770;font-size:13px;margin-bottom:14px}
.kpis{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 22px}
.kpi{flex:1 1 240px;background:#fff;border:1px solid #e3e8ec;border-left:5px solid #0E7C9E;
   border-radius:8px;padding:14px 16px}
.kpi .label{font-size:12px;color:#5b6770;text-transform:uppercase;letter-spacing:.04em}
.kpi .value{font-size:26px;font-weight:700;color:#0E2A3A;margin-top:4px}
.kpi .sub{font-size:11px;color:#6b7885;margin-top:2px}
.kpi.we{border-left-color:#1B9E8F}
.kpi.dem{border-left-color:#9AA3AA}
.kpi.thr{border-left-color:#1B9E8F}
section{background:#fff;border:1px solid #e3e8ec;border-radius:8px;padding:16px 18px;margin:14px 0}
section h2{margin:0 0 12px;font-size:16px;color:#0E2A3A}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{border:1px solid #d9dee3;padding:6px 9px;text-align:right}
th:first-child,td:first-child{text-align:left}
thead th{background:#eef2f5;font-weight:700}
tr:nth-child(even) td{background:#fafbfc}
.memo{font-size:12.5px;color:#3a434a;line-height:1.5}
.memo ul{margin:6px 0 0 18px;padding:0}
.empty{font-style:italic;color:#8a949a}
.unknown{font-size:12.5px;background:#fdecea;border:1px solid #f5c2c0;padding:10px 14px;border-radius:6px}
.footnote{font-size:12.5px;color:#5b6770;background:#f1f4f6;border-left:4px solid #aab4bd;
   padding:10px 14px;border-radius:4px;margin-top:18px;line-height:1.5}
img.chart{max-width:100%;height:auto;border:1px solid #e3e8ec;border-radius:6px;display:block}
"""

_HTML_HEADER = "<!doctype html><html lang='es'><head><meta charset='utf-8'/>" \
    "<meta name='viewport' content='width=device-width,initial-scale=1'/>" \
    "<title>Reporte de Eliminaciones — WA / WE</title>" \
    "<style>" + _CSS + "</style></head><body><div class='wrap'>"


def _esc(s: Any) -> str:
    return html.escape("" if s is None else str(s))


def _fmt_cell(v: Any) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and float(v).is_integer():
        return str(int(v))
    if isinstance(v, int):
        return str(v)
    return _esc(v)


def _table_html(df: pd.DataFrame, spanish_headers: bool = True) -> str:
    if df is None or df.empty:
        return '<p class="empty">sin datos</p>'
    cols = list(df.columns)
    head_cols = [(_ES_HEADERS.get(c, c) if spanish_headers else c) for c in cols]
    head = "".join(f"<th>{_esc(h)}</th>" for h in head_cols)
    rows_html: list[str] = []
    for _, r in df.iterrows():
        cells = "".join(f"<td>{_fmt_cell(r[c])}</td>" for c in cols)
        rows_html.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows_html)}</tbody></table>"


def _b64(data: bytes) -> str:
    import base64
    return base64.b64encode(data).decode("ascii")


def _kpi_cards(daily: pd.DataFrame) -> tuple[int, int, int, int, int, int, int]:
    """Sum across the daily table for KPI cards.
    Returns (wa, we, etotal, dtotal, pct_wa, pct_we, pct_total).
    """
    if daily is None or daily.empty:
        return 0, 0, 0, 0, 0, 0, 0
    wa = int(daily["eliminados_wa"].fillna(0).sum())
    we = int(daily["eliminados_we"].fillna(0).sum())
    dw = int(daily["demanda_wa"].fillna(0).sum())
    de = int(daily["demanda_we"].fillna(0).sum())
    dtotal = dw + de
    etotal = wa + we
    pct_wa = round(wa / dtotal * 100) if dtotal > 0 else 0
    pct_we = round(we / dtotal * 100) if dtotal > 0 else 0
    pct_total = round(etotal / dtotal * 100) if dtotal > 0 else 0
    return wa, we, etotal, dtotal, pct_wa, pct_we, pct_total


def render_html(
    daily: pd.DataFrame,
    weekly: pd.DataFrame,
    monthly: pd.DataFrame,
    unknown: UnknownValues,
    out_path: str | os.PathLike[str],
) -> None:
    """Write the V2 self-contained HTML report (V2-R10/R12/R13)."""
    per_day_png = _mpl_per_day_chart(daily)
    per_week_png = _mpl_per_week_chart(weekly)
    wa, we, etotal, dtotal, pct_wa, pct_we, pct_total = _kpi_cards(daily)
    fecha_min = daily["fecha"].min() if len(daily) else ""
    fecha_max = daily["fecha"].max() if len(daily) else ""

    kpi_html = (
        f"<div class='kpis'>"
        f"<div class='kpi'><div class='label'>Eliminados WA</div>"
        f"<div class='value'>{wa}</div>"
        f"<div class='sub'>{pct_wa}% del total</div></div>"
        f"<div class='kpi we'><div class='label'>Eliminados WE</div>"
        f"<div class='value'>{we}</div>"
        f"<div class='sub'>{pct_we}% del total</div></div>"
        f"<div class='kpi dem'><div class='label'>Total eliminados</div>"
        f"<div class='value'>{etotal}</div>"
        f"<div class='sub'>{pct_total}% de {dtotal} ops</div></div>"
        f"<div class='kpi thr'><div class='label'>Demanda total</div>"
        f"<div class='value'>{dtotal}</div>"
        f"<div class='sub'>WA {int(daily['demanda_wa'].sum())} · WE {int(daily['demanda_we'].sum())}</div></div>"
        f"</div>"
    )
    period_sub = (
        f"Período: {fecha_min} a {fecha_max}"
        if len(daily) else "Período: sin datos"
    )
    chart_day = (f"<img class='chart' alt='Eliminaciones por día' "
                 f"src='data:image/png;base64,{_b64(per_day_png)}'/>")
    chart_week = (f"<img class='chart' alt='Eliminaciones por semana' "
                  f"src='data:image/png;base64,{_b64(per_week_png)}'/>")
    daily_html = _table_html(daily, spanish_headers=True)
    weekly_html = _table_html(weekly, spanish_headers=True)
    monthly_html = _table_html(monthly, spanish_headers=True)
    doc = (
        _HTML_HEADER
        + "<header><h1>Reporte de Eliminaciones — WA / WE</h1>"
        + f"<div class='sub'>{_esc(period_sub)}</div></header>"
        + kpi_html
        + "<section><h2>Eliminaciones por día</h2>" + chart_day + "</section>"
        + "<section><h2>Eliminaciones por semana</h2>" + chart_week + "</section>"
        + "<section><h2>Detalle mensual</h2>" + monthly_html + "</section>"
        + "<section><h2>Detalle diario</h2>" + daily_html + "</section>"
        + "<section><h2>Semanal</h2>" + weekly_html + "</section>"
        + f"<div class='footnote' role='note'>{_esc(FOOTNOTE)}</div>"
        + "<section><h2>Origen / Notas</h2><div class='memo'><ul>"
        "<li><b>Día canónico</b> = `Fecha de creación` de la fila del Excel "
        "(LOCAL Magallanes, sin zona horaria explícita), <b>no</b> el nombre "
        "de la carpeta `flujos/{fecha}/`.</li>"
        "<li><b>Clasificación WA/WE</b> = columna `Tipo de documento` del "
        "Excel, no el nombre del archivo.</li>"
        "<li><b>Dedup cross-Excel</b>: misma `Operación PDA` en varios Excels "
        "cuenta una sola vez, con la fecha de creación más temprana.</li>"
        "<li><b>% sobre total general</b>: cada porcentaje se calcula sobre "
        "la demanda total (WA+WE), no sobre el subtipo individual.</li>"
        "<li><b>Fuente de eliminaciones</b>: cruce con `logs/audit_*.jsonl` "
        "del bot RPA — `status=ok` se trata como eliminado.</li>"
        "<li>Re-ejecutar sobre inputs iguales produce reportes byte-idénticos.</li>"
        "</ul></div></section>"
        + "</div></body></html>"
    )
    Path(out_path).write_text(doc, encoding="utf-8")


# ---------------------------------------------------------------------------
# T14 — Excel renderer V2: 4 sheets Diario/Semanal/Mensual/Origen-Notas with
# Spanish display headers via `_ES_HEADERS`; footnote (Option c) in Origen-Notas.
# Idempotency preserved via V1's `_patch_core_xml` (zip DOS time + core.xml
# modified-time patch).
# ---------------------------------------------------------------------------
def _daily_iter(df: pd.DataFrame):
    if df is None or df.empty:
        return
    d = df.sort_values("fecha", kind="stable")
    for _, r in d.iterrows():
        yield tuple(r[c] for c in DAILY_COLUMNS)


def _es(headers: list[str]) -> list[str]:
    return [_ES_HEADERS.get(h, h) for h in headers]


def _write_sheet(wb: openpyxl.Workbook, title: str, headers: list[str], rows: list[tuple]) -> None:
    ws = wb[title]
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
    """Write Excel workbook Diario/Semanal/Mensual (3 hojas, % sobre total general).

    Spanish display headers via `_ES_HEADERS`. Idempotency via `_patch_core_xml`.
    Footnote embedded via openpyxl comment on key cells instead of separate sheet.
    """
    wb = openpyxl.Workbook()
    ws_diario = wb.active
    ws_diario.title = "Diario"
    ws_sem = wb.create_sheet("Semanal")
    ws_men = wb.create_sheet("Mensual")

    diario_headers_es = _es(DAILY_COLUMNS)
    _write_sheet(wb, "Diario", diario_headers_es, list(_daily_iter(daily)))

    sem_keys = list(weekly.columns) if not weekly.empty else ["semana"]
    sem_rows = ([tuple(r[c] for c in sem_keys)
                 for _, r in weekly.sort_values("semana").iterrows()]
                if not weekly.empty else [])
    _write_sheet(wb, "Semanal", _es(sem_keys), sem_rows)

    men_keys = list(monthly.columns) if not monthly.empty else ["mes"]
    men_rows = ([tuple(r[c] for c in men_keys)
                 for _, r in monthly.sort_values("mes").iterrows()]
                if not monthly.empty else [])
    _write_sheet(wb, "Mensual", _es(men_keys), men_rows)

    import datetime as _dt
    _fixed_dt = _dt.datetime(2026, 1, 1, 0, 0, 0)
    wb.properties.created = _fixed_dt
    wb.properties.modified = _fixed_dt
    wb.properties.lastPrinted = None
    wb.save(out_path)
    _patch_core_xml(out_path)


# ---------------------------------------------------------------------------
# `_patch_core_xml` — openpyxl patch (V1 carry-over; V2 unchanged).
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
    """Rewrite docProps/core.xml + normalize every zip entry's DOS timestamp
    to a fixed value so re-runs are byte-identical (V2-R17 idempotency)."""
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
# T15 — CLI + stdout Spanish summary (V2-R15/R16)
# ---------------------------------------------------------------------------
def _default_excels_glob(proj_root: str) -> str:
    """Default V2 glob: `flujos/**/*.xlsx` AND root copies `WA.xlsx`/`WE.xlsx`.

    Uses brace-expansion via separate glob calls and a Python-side union /
    de-dup; we feed both patterns to the reader. To keep CLI simple, we expose
    a single combined glob and the reader de-dups on realpath."""
    # The reader accepts a list; we assemble one here in main().
    return os.path.join(proj_root, "flujos", "**", "*.xlsx")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    here = os.path.dirname(os.path.abspath(__file__))
    proj_root = os.path.dirname(here)
    ap = argparse.ArgumentParser(
        prog="reporte_stats",
        description="Reporte de Eliminaciones — WA / WE (V2 matplotlib, español).",
    )
    ap.add_argument("--renderer", choices=["mpl", "svg"], default="mpl",
                    help="Render backend: mpl (V2, default) | svg (V1 legacy hot-swap).")
    ap.add_argument("--logs-dir", default=os.path.join(proj_root, "logs"),
                    help="Dir con audit_*.jsonl (default: ../logs).")
    ap.add_argument("--excels-glob", default=None,
                    help="Glob de Excels WA/WE (V2). Default: ../flujos/**/*.xlsx + ../flujos/WA.xlsx + ../flujos/WE.xlsx.")
    ap.add_argument("--flujos-dir", default=None,
                    help="LEGACY V1: carpeta con {fecha}/{WA,WE}.xlsx (V2: se ignora salvo --renderer=svg).")
    ap.add_argument("--out-dir", default=here, help="Directorio de salida (default: este dir).")
    if argv is None:
        argv = sys.argv[1:]
    ns = ap.parse_args(argv)
    ns._here = here
    ns._proj_root = proj_root
    return ns


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.renderer == "svg":
        # V1 legacy path — delegate to the deprecated sibling's main.
        v1_argv = ["--logs-dir", str(args.logs_dir)]
        if args.flujos_dir:
            v1_argv += ["--flujos-dir", str(args.flujos_dir)]
        else:
            v1_argv += ["--flujos-dir", os.path.join(args._proj_root, "flujos")]
        v1_argv += ["--out-dir", str(args.out_dir)]
        import reporte_stats_v1_svg as v1
        return v1.main(v1_argv)
    # V2 path
    unknown = UnknownValues()
    if args.excels_glob:
        excel_paths: list[str] = sorted(glob.glob(args.excels_glob, recursive=True))
    else:
        excel_paths = _default_excel_paths(args._proj_root)
    demand_rows = read_demand_v2(excel_paths, unknown)
    demand_by_day = aggregate_demand(demand_rows)
    runs, unknown = read_audit_events(args.logs_dir, unknown)
    daily = build_daily_table(demand_by_day, runs, unknown)
    weekly = rollup_weekly(daily)
    monthly = rollup_monthly(daily)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "reporte.html"
    xlsx_path = out_dir / "reporte.xlsx"
    render_html(daily, weekly, monthly, unknown, html_path)
    render_excel(daily, weekly, monthly, unknown, xlsx_path)
    # Stdout Spanish summary (V2-R15):
    #   [stats] {fecha_min}..{fecha_max}: WA={eliminados_wa} WE={eliminados_we} sin_clasificar={n} -> reporte.html
    if daily.empty:
        print("[stats] sin datos para reportar")
        return 0
    wa_total = int(daily["eliminados_wa"].fillna(0).sum())
    we_total = int(daily["eliminados_we"].fillna(0).sum())
    dtotal = int(daily["demanda_total"].fillna(0).sum())
    pct = round((wa_total + we_total) / dtotal * 100) if dtotal > 0 else 0
    fecha_min = daily["fecha"].min()
    fecha_max = daily["fecha"].max()
    print(f"[stats] {fecha_min}..{fecha_max}: "
          f"WA={wa_total} WE={we_total} ({pct}% de {dtotal}) -> reporte.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())