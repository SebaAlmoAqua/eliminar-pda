# -*- coding: utf-8 -*-
"""ETL Export: assemble run envelope and POST to configurable endpoint."""
from __future__ import annotations

import json
import logging
import urllib.request
from datetime import datetime, timezone
from typing import Any

from bot.color_detect import ColorProfile
from bot.logging_audit import AuditEvent
from bot.timing_profile import TimingProfile

logger = logging.getLogger(__name__)


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EtlExporter:
    """Assemble PDA run artifacts into a JSON envelope and POST to ETL endpoint.

    Soft-fail: all exceptions are caught, logged as warnings, and the run
    continues normally. Dry-run mode skips the HTTP call entirely.
    """

    def __init__(
        self,
        endpoint_url: str,
        timeout_s: int = 30,
        dry_run: bool = False,
    ) -> None:
        self.endpoint_url = endpoint_url
        self.timeout_s = timeout_s
        self.dry_run = dry_run

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build_envelope(
        self,
        audit_events: list[AuditEvent],
        summary: dict[str, Any],
        color_profile: ColorProfile | None,
        timing_profile: TimingProfile | None,
        calibration: dict[str, Any],
        runtime_config: dict[str, Any],
        config_id: str,
        wa_data: list[dict] | None = None,
        we_data: list[dict] | None = None,
    ) -> dict[str, Any]:
        """Assemble a complete run envelope dict per FS-ETL-001.

        Parameters
        ----------
        audit_events:
            Timeline of AuditEvent instances from this run.
        summary:
            Result summary from reconstruct_summary() with counts,
            final_state, reason, voided/skipped/stopped lists.
        color_profile:
            Learned color profile, or None.
        timing_profile:
            Learned timing profile, or None.
        calibration:
            Full calibration dict (frac_xy, list_row, sap_window, …).
        runtime_config:
            Raw config.yaml root dict for audit trail.
        config_id:
            Stable identifier from config.yaml.
        wa_data:
            Full WA row data as list of dicts, or None.
        we_data:
            Full WE row data as list of dicts, or None.

        Returns
        -------
        dict with keys matching the ETL envelope schema.
        """
        counts = summary.get("counts", {})
        envelope: dict[str, Any] = {
            "run_id": summary.get("run_id", ""),
            "config_id": config_id,
            "timestamp": _iso_now(),
            "final_state": summary.get("final_state", ""),
            "reason": summary.get("reason"),
            "counts": {
                "voided": counts.get("voided", 0),
                "skipped": counts.get("skipped", 0),
                "stopped": counts.get("stopped", 0),
            },
            "voided": summary.get("voided", []),
            "skipped": summary.get("skipped", []),
            "stopped": summary.get("stopped", []),
            "audit_events": [e.to_dict() if isinstance(e, AuditEvent) else e for e in audit_events],
            "color_profile": self._serialize_color_profile(color_profile),
            "timing_profile": self._serialize_timing_profile(timing_profile),
            "calibration": calibration,
            "runtime_config": runtime_config,
        }
        if wa_data is not None:
            envelope["wa_data"] = wa_data
        if we_data is not None:
            envelope["we_data"] = we_data
        return envelope

    def send(self, envelope: dict[str, Any]) -> bool:
        """POST envelope as JSON to the ETL endpoint.

        Returns True on success (HTTP 2xx) or dry-run; False on any error.
        Logs warning on failure — never raises.
        """
        if self.dry_run:
            return True

        body = json.dumps(envelope, indent=2, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                if 200 <= resp.status < 300:
                    return True
                logger.warning(
                    "ETL POST returned HTTP %s for %s",
                    resp.status,
                    self.endpoint_url,
                )
                return False
        except Exception as exc:
            logger.warning(
                "ETL POST failed for %s: %s",
                self.endpoint_url,
                exc,
            )
            return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_color_profile(cp: ColorProfile | None) -> dict[str, Any] | None:
        if cp is None:
            return None
        return {
            "red_samples": cp.red_samples,
            "green_samples": cp.green_samples,
            "sample_count": cp.sample_count,
            "learned_thresholds": cp.learned_thresholds,
        }

    @staticmethod
    def _serialize_timing_profile(tp: TimingProfile | None) -> dict[str, Any] | None:
        if tp is None:
            return None
        return {
            "samples": tp._data if hasattr(tp, "_data") else {},
            "summary": tp.summary,
        }
