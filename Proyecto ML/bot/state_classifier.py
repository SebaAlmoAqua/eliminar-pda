# -*- coding: utf-8 -*-
"""Module D — StateClassifier: detect SAP visual states (popup, modal, lista, detalle, error)."""
from __future__ import annotations

import enum
import logging
from typing import Any

logger = logging.getLogger(__name__)


class SapState(str, enum.Enum):
    """SAP screen visual states detected by the classifier."""

    LISTA = "lista"
    DETALLE = "detalle"
    POPUP = "popup"
    ERROR = "error"
    UNKNOWN = "unknown"


class StateClassifier:
    """Classify SAP window state using text/OCR data from key screen regions.

    Pure text-heuristic classifier that examines ``title`` and ``body``
    region strings to determine the current SAP visual state.  Designed
    for offline testing — regions are injected directly rather than
    captured from the live screen.

    Unknown state produces a ``logging.WARNING`` and returns
    ``SapState.UNKNOWN`` so the caller can continue the flow.

    Parameters
    ----------
    config : dict or None
        Optional overrides:

        - ``popup_keywords`` (list[str]): words that indicate a popup
          dialog.  Defaults to ``["confirm", "anular", "si", "warning",
          "aviso", "mensaje"]``.
        - ``detail_substr`` (str): substring that identifies a detail
          screen.  Defaults to ``"operación pda"``.
    """

    _DEFAULT_POPUP_KEYWORDS: list[str] = [
        "confirm",
        "anular",
        "si",
        "warning",
        "aviso",
        "mensaje",
    ]
    _DEFAULT_DETAIL_SUBSTR: str = "operación pda"
    _DETAIL_ACCENT_FALLBACK: str = "operaci"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}
        self._popup_keywords = self.config.get(
            "popup_keywords", list(self._DEFAULT_POPUP_KEYWORDS)
        )
        self._detail_substr = self.config.get(
            "detail_substr", self._DEFAULT_DETAIL_SUBSTR
        )

    # ── public API ───────────────────────────────────────────────────────

    def classify(self, regions: dict[str, str] | None = None) -> SapState:
        """Return the current SAP screen state based on visual cues.

        Parameters
        ----------
        regions : dict[str, str] or None
            Dict with at least ``"title"`` and ``"body"`` keys containing
            OCR-extracted text from screen regions.  Injected for tests;
            normally gathered from a live screen capture.  ``None`` or
            missing keys are handled gracefully.

        Returns
        -------
        SapState
            The classified state (never raises).
        """
        if regions is None:
            logger.warning(
                "StateClassifier: no region data — returning UNKNOWN"
            )
            return SapState.UNKNOWN

        title = (regions.get("title") or "").lower()
        body = (regions.get("body") or "").lower()

        # Priority 1 — error supersedes everything (safety-first)
        if self._is_error_text(title, body):
            return SapState.ERROR

        # Priority 2 — popup dialog
        if self._is_popup_text(title, body):
            return SapState.POPUP

        # Priority 3 — detail screen (Operación PDA)
        if self._is_detail_text(title, body):
            return SapState.DETALLE

        # Priority 4 — list / main screen
        if self._is_list_text(title, body):
            return SapState.LISTA

        # None matched → UNKNOWN (continue, don't stop)
        logger.warning(
            "StateClassifier: UNKNOWN SAP state (title=%r, body=%r)",
            regions.get("title", ""),
            regions.get("body", ""),
        )
        return SapState.UNKNOWN

    def is_popup(self, regions: dict[str, str] | None = None) -> bool:
        """Return True if the screen currently shows a popup dialog."""
        return self.classify(regions) == SapState.POPUP

    def is_error(self, regions: dict[str, str] | None = None) -> bool:
        """Return True if the screen currently shows an error screen."""
        return self.classify(regions) == SapState.ERROR

    # ── internal text heuristics (pure, unit-testable) ───────────────────

    @staticmethod
    def _is_error_text(title: str, body: str) -> bool:
        return "error" in title or "error" in body

    def _is_popup_text(self, title: str, body: str) -> bool:
        combined = f"{title} {body}"
        for kw in (k.lower() for k in self._popup_keywords):
            if kw in combined:
                return True
        return False

    def _is_detail_text(self, title: str, body: str) -> bool:
        combined = f"{title} {body}"
        if self._detail_substr.lower() in combined:
            return True
        # Accent-tolerant: "operaci" matches Operación / Operacion
        if self._DETAIL_ACCENT_FALLBACK in combined and "pda" in combined:
            return True
        return False

    @staticmethod
    def _is_list_text(title: str, body: str) -> bool:
        combined = f"{title} {body}"
        return "softproviding" in combined
