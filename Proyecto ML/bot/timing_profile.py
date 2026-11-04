# -*- coding: utf-8 -*-
"""Module C — TimingProfile: measure SAP response times and adapt waits dynamically."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class TimingProfile:
    """Track per-operation SAP response times and compute adaptive wait values.

    Records elapsed wall-clock time for each named SAP operation (select,
    dblclick, anular, enter, go_to_list), computes P50/P90 percentiles,
    and returns recommended wait values clamped within configurable bounds.
    """

    # Map operation names → timing dict keys used by VoidRunner._sleep()
    OPERATION_KEYS: dict[str, str] = {
        "select": "after_select_s",
        "dblclick": "after_dblclick_s",
        "anular": "after_anular_s",
        "enter": "after_enter_s",
        "go_to_list": "after_go_to_list_s",
    }

    def __init__(
        self,
        path: Path | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize TimingProfile.

        Parameters
        ----------
        path:
            Optional path to a JSON file from which to load prior timing
            samples at startup.
        config:
            Optional dict with keys: ``default_wait`` (float),
            ``min_wait_s`` (float), ``max_wait_s`` (float).
        """
        self._path = path
        cfg = config or {}
        self._default_wait: float = float(cfg.get("default_wait", 0.5))
        self._min_wait: float = float(cfg.get("min_wait_s", 0.1))
        self._max_wait: float = float(cfg.get("max_wait_s", 5.0))
        self._data: dict[str, list[float]] = {}

        if path is not None and path.exists():
            self.load(path)

    # -- public API ---------------------------------------------------------

    def record(self, operation: str, elapsed: float) -> None:
        """Record the elapsed wall-clock time for a named operation."""
        if operation not in self._data:
            self._data[operation] = []
        self._data[operation].append(elapsed)

    def get_wait(self, operation: str) -> float:
        """Return the recommended wait time for an operation, clamped to [min, max].

        Returns the P50 (median) of recorded samples for the operation,
        clamped between the configured ``min_wait_s`` and ``max_wait_s``.
        If no samples exist for the operation, returns ``default_wait``.
        """
        samples = self._data.get(operation)
        if not samples:
            return self._default_wait
        p50 = _percentile(sorted(samples), 50)
        return max(self._min_wait, min(p50, self._max_wait))

    def apply_to(
        self,
        timing: dict[str, float],
        min_bound: float | None = None,
        max_bound: float | None = None,
    ) -> dict[str, float]:
        """Return a *new* timing dict with learned P50 values overridden.

        For each known operation that has recorded samples, replaces the
        corresponding timing key's value with the learned P50 (clamped).
        Keys without samples are left unchanged.

        Parameters
        ----------
        timing:
            The original timing dict (e.g. ``rt.timing``).
        min_bound, max_bound:
            Optional overrides for the clamping bounds.  Falls back to the
            instance-level ``min_wait_s`` / ``max_wait_s`` if omitted.
        """
        lo = self._min_wait if min_bound is None else min_bound
        hi = self._max_wait if max_bound is None else max_bound
        result = dict(timing)
        for op, key in self.OPERATION_KEYS.items():
            samples = self._data.get(op)
            if samples:
                p50 = _percentile(sorted(samples), 50)
                result[key] = max(float(lo), min(p50, float(hi)))
        return result

    def load(self, path: Path) -> None:
        """Load timing samples from a JSON file.

        Expected format: ``{"samples": {"operation": [float, ...], ...}}``
        """
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            stored = raw.get("samples", {})
            self._data = {
                op: list(samples) for op, samples in stored.items()
            }
            logger.info("Loaded timing profile from %s", path)
        except (FileNotFoundError, json.JSONDecodeError, TypeError) as exc:
            logger.warning("Could not load timing profile %s: %s", path, exc)

    def save(self, path: Path) -> None:
        """Save timing samples to a JSON file (atomic write via temp + rename)."""
        payload = {
            "samples": self._data,
            "summary": self.summary,
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(path)
        logger.info("Saved timing profile to %s", path)

    @property
    def summary(self) -> dict[str, Any]:
        """Return per-operation stats: min, max, avg, count, p50, p90."""
        result: dict[str, Any] = {}
        for op, samples in self._data.items():
            if not samples:
                continue
            s = sorted(samples)
            n = len(s)
            result[op] = {
                "min": s[0],
                "max": s[-1],
                "avg": sum(s) / n,
                "count": n,
                "p50": _percentile(s, 50),
                "p90": _percentile(s, 90),
            }
        return result


# -- helpers -----------------------------------------------------------------

def _percentile(sorted_samples: list[float], p: int) -> float:
    """Return the *p*-th percentile from a *sorted* list of samples.

    ``p`` is an integer in [0, 100].  Uses the nearest-rank method:
    ``idx = min(int(n * p / 100), n - 1)``.
    """
    n = len(sorted_samples)
    if n == 0:
        return 0.0
    idx = min(int(n * p / 100), n - 1)
    return sorted_samples[idx]
