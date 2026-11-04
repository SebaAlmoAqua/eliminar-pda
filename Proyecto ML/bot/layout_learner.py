# -*- coding: utf-8 -*-
"""Module A — LayoutLearner: auto-calibrate SAP window coordinates at startup."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from bot.sap_window import Rect, get_foreground_rect

__all__ = [
    "LayoutResult",
    "LayoutLearner",
]

logger = logging.getLogger(__name__)


@dataclass
class LayoutResult:
    """Result of a full calibration cycle."""

    calibration: dict[str, Any] = field(default_factory=dict)
    changed: bool = False
    fallback_used: bool = False


class LayoutLearner:
    """Auto-detect SAP window layout at startup and update calibration.

    Uses injectable ``rect_fn`` so offline tests don't need a live SAP window.
    The pixel-level row and button detection is stubbed by default and can be
    replaced via config-driven extension or injected fns in later modules.
    """

    def __init__(
        self,
        calib: dict[str, Any],
        config: dict[str, Any],
        *,
        rect_fn: Callable[[], Rect | None] | None = None,
    ) -> None:
        self.calib = dict(calib)  # defensive copy — do not mutate caller's dict
        self.config = config
        self.rect_fn = rect_fn or get_foreground_rect

    # ── A.1: Window detection ──────────────────────────────────────────────

    def detect_window(self) -> Rect | None:
        """Return the foreground SAP window rect, or None if not found."""
        return self.rect_fn()

    # ── A.2: Row detection ─────────────────────────────────────────────────

    def detect_first_row(self) -> int | None:
        """Detect the first PDA row's Y position (absolute screen pixel).

        Uses existing calibration fractions when pixel-level scanning is not
        available. Returns None when the window or calibration data is missing.
        """
        rect = self.detect_window()
        if rect is None:
            return None
        cal = self.calib.get("list_row", {})
        frac = cal.get("list_anchor_frac_xy", {})
        if frac and "fy" in frac:
            return rect.T + int(rect.H * float(frac["fy"]))
        return None

    # ── A.2: Button validation ─────────────────────────────────────────────

    def validate_button(self, frac_key: str = "frac_xy") -> bool:
        """Validate that a button position exists in calibration.

        Returns True when the fraction key has both ``fx`` and ``fy``.
        Production pixel-level edge detection can be added later.
        """
        frac = self.calib.get(frac_key, {})
        if not isinstance(frac, dict):
            return False
        return "fx" in frac and "fy" in frac

    # ── A.3 / A.4: Full calibration cycle ──────────────────────────────────

    def calibrate(self) -> LayoutResult:
        """Run full calibration: detect window, update calib, return result.

        Steps:
        1. Detect SAP window via ``rect_fn``
        2. If found, update ``sap_window`` and ``last_rect`` in calibration
        3. Detect first row Y position and update list_anchor_frac_xy
        4. Return LayoutResult with changed/fallback_used flags
        """
        rect = self.detect_window()
        fallback_used = rect is None

        if rect is not None:
            old_rect = self.calib.get("sap_window")
            changed = (
                old_rect is None
                or old_rect.get("L") != rect.L
                or old_rect.get("T") != rect.T
                or old_rect.get("W") != rect.W
                or old_rect.get("H") != rect.H
            )
            self.calib["sap_window"] = rect.as_dict()
            self.calib.setdefault("window_notes", {})["last_rect"] = rect.as_dict()

            # Update row anchor from detected first_row
            anchor_y = self.detect_first_row()
            if anchor_y is not None:
                fy = (anchor_y - rect.T) / rect.H if rect.H > 0 else 0.0
                self.calib.setdefault("list_row", {})["list_anchor_frac_xy"] = {
                    "fx": 0.1917,
                    "fy": round(fy, 4),
                }
        else:
            changed = False

        return LayoutResult(
            calibration=self.calib,
            changed=changed,
            fallback_used=fallback_used,
        )

    def save(self, path: Path) -> None:
        """Write calibration to JSON file.

        Merges with existing file contents to preserve known-good values.
        Keys whose value is ``None`` are excluded to prevent accidental
        overwrites (A.4 fallback safety).
        """
        existing: dict[str, Any] = {}
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))

        merged = {
            **existing,
            **{k: v for k, v in self.calib.items() if v is not None},
        }
        path.write_text(
            json.dumps(merged, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )