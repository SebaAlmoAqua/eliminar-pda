# -*- coding: utf-8 -*-
"""Audit log — reconstruct voided / skipped / stopped + reasons. No secrets."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

__all__ = [
    "AuditEvent",
    "AuditLog",
    "reconstruct_summary",
    "FORBIDDEN_KEYS",
]

FORBIDDEN_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "authorization",
        "credential",
    }
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _scrub(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in FORBIDDEN_KEYS:
            continue
        out[k] = v
    return out


@dataclass
class AuditEvent:
    ts_iso: str
    event: str
    op: str | None = None
    status: str | None = None  # ok | skip | stop | voided
    reason: str | None = None
    fsm_state: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "ts_iso": self.ts_iso,
            "event": self.event,
            "op": self.op,
            "status": self.status,
            "reason": self.reason,
            "fsm_state": self.fsm_state,
        }
        d.update(_scrub(self.detail))
        return _scrub(d)


class AuditLog:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.events: list[AuditEvent] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(
        self,
        event: str,
        *,
        op: str | None = None,
        status: str | None = None,
        reason: str | None = None,
        fsm_state: str | None = None,
        **detail: Any,
    ) -> AuditEvent:
        ev = AuditEvent(
            ts_iso=_now_iso(),
            event=event,
            op=op,
            status=status,
            reason=reason,
            fsm_state=fsm_state,
            detail=_scrub(detail),
        )
        self.events.append(ev)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(ev.to_dict(), ensure_ascii=False) + "\n")
        return ev

    def load_jsonl(self, path: str | Path) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        p = Path(path)
        if not p.is_file():
            return rows
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
        return rows


# Lifecycle bookkeeping — never count as voided/skipped/stopped rows
_LIFECYCLE_EVENTS = frozenset(
    {
        "run_start",
        "run_end",
        "reanchor_pause",
        "capture_fail",
        "action_error",
    }
)


def reconstruct_summary(events: Iterable[dict[str, Any] | AuditEvent]) -> dict[str, Any]:
    """Build voided / skipped / stopped lists + reasons from audit stream."""
    voided: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    stopped: list[dict[str, Any]] = []

    for raw in events:
        if isinstance(raw, AuditEvent):
            e = raw.to_dict()
        else:
            e = dict(raw)
        status = (e.get("status") or "").lower()
        event = (e.get("event") or "").lower()
        if event in _LIFECYCLE_EVENTS:
            continue
        row = {
            "op": e.get("op"),
            "reason": e.get("reason"),
            "fsm_state": e.get("fsm_state"),
            "ts_iso": e.get("ts_iso"),
            "event": e.get("event"),
        }
        if status in {"ok", "voided"} or event in {"voided", "anular_ok"}:
            if status == "skip":
                skipped.append(row)
            elif status == "stop" or event == "stop":
                stopped.append(row)
            else:
                voided.append(row)
        elif status == "skip" or event.endswith("skip"):
            skipped.append(row)
        elif status == "stop" or event in {"stop", "error_stop"}:
            stopped.append(row)

    return {
        "voided": voided,
        "skipped": skipped,
        "stopped": stopped,
        "counts": {
            "voided": len(voided),
            "skipped": len(skipped),
            "stopped": len(stopped),
        },
    }
