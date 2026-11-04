# -*- coding: utf-8 -*-
"""Pixel color detection for SAP PDA rows. Level 0 — rules-first, learning-capable."""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class ColorThresholds:
    """RGB thresholds for red/green classification. Overridable via learned profile."""
    red_r_min: int = 150
    green_g_max: int = 100
    blue_b_max: int = 100
    green_g_min: int = 100
    red_r_max: int = 100


def sample_row_pixel(
    rect,  # Rect from bot.sap_window
    x_frac: float,
    y: int,
    grab_fn: Callable | None = None,
) -> tuple[int, int, int]:
    """Sample RGB pixel at fractional X and absolute Y inside SAP window bbox.

    In production, uses PIL.ImageGrab.grab(bbox). Tests inject grab_fn.
    """
    if grab_fn is None:
        try:
            from PIL import ImageGrab
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Pillow required for live pixel sampling") from exc
        grab_fn = ImageGrab.grab  # type: ignore[assignment]

    bbox = (rect.L, rect.T, rect.L + rect.W, rect.T + rect.H)
    x = int(rect.L + rect.W * x_frac)
    img = grab_fn(bbox)
    pixel = img.getpixel((x - rect.L, y - rect.T))  # image-local coords
    # pixel may be an int (P mode) or tuple (RGB)
    if isinstance(pixel, int):
        return (pixel, pixel, pixel)
    return tuple(pixel[:3])  # type: ignore[return-value]


def is_row_red(rgb: tuple[int, int, int], thresholds: ColorThresholds | None = None) -> bool:
    """True if pixel looks like a red (already-anulada) PDA row."""
    t = thresholds or ColorThresholds()
    r, g, b = rgb
    return r > t.red_r_min and g < t.green_g_max and b < t.blue_b_max


def is_row_green(rgb: tuple[int, int, int], thresholds: ColorThresholds | None = None) -> bool:
    """True if pixel looks like a green (voidable) PDA row."""
    t = thresholds or ColorThresholds()
    r, g, b = rgb
    return g > t.green_g_min and r < t.red_r_max


class ColorProfile:
    """Loads/saves learned RGB samples from color_profile.json.

    Accumulates red_samples and green_samples. After >= 10 per class,
    derived thresholds via median + midpoint.

    Design principle: "AI does not decide; AI only perceives."
    Color detection is a perception gate — never authorizes void.
    """

    def __init__(self, path: Path):
        self.path = path
        self.red_samples: list[list[int]] = []
        self.green_samples: list[list[int]] = []
        self.learned_thresholds: dict[str, int] | None = None
        self.sample_count: int = 0
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.red_samples = raw.get("red_samples", [])
            self.green_samples = raw.get("green_samples", [])
            self.learned_thresholds = raw.get("learned_thresholds")
            self.sample_count = len(self.red_samples) + len(self.green_samples)
        except (json.JSONDecodeError, OSError):
            return

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {
                    "red_samples": self.red_samples,
                    "green_samples": self.green_samples,
                    "learned_thresholds": self.learned_thresholds,
                    "sample_count": self.sample_count,
                    "updated_at": _iso_now(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def should_use_learned(self) -> bool:
        return len(self.red_samples) >= 10 and len(self.green_samples) >= 10

    def append_sample(self, rgb: tuple[int, int, int], classification: str) -> None:
        entry = list(rgb)
        if classification == "red":
            self.red_samples.append(entry)
        elif classification == "green":
            self.green_samples.append(entry)
        else:
            return  # unknown — don't store
        self.sample_count += 1

    def persist(self) -> None:
        self._save()

    def compute_learned_thresholds(self) -> ColorThresholds:
        """Derive thresholds from median R/G/B of red and green samples.

        red_r_min = median(red.R)
        green_g_max = floor((median(red.G) + median(green.G)) / 2)
        blue_b_max = floor((median(red.B) + median(green.B)) / 2)
        green_g_min = median(green.G)
        red_r_max = floor((median(red.R) + median(green.R)) / 2)

        Persists result in self.learned_thresholds.
        """
        rd_r = _median_channel(self.red_samples, 0)
        rd_g = _median_channel(self.red_samples, 1)
        rd_b = _median_channel(self.red_samples, 2)
        gr_r = _median_channel(self.green_samples, 0)
        gr_g = _median_channel(self.green_samples, 1)
        gr_b = _median_channel(self.green_samples, 2)

        t = ColorThresholds(
            red_r_min=int(rd_r),
            green_g_max=int((rd_g + gr_g) / 2),
            blue_b_max=int((rd_b + gr_b) / 2),
            green_g_min=int(gr_g),
            red_r_max=int((rd_r + gr_r) / 2),
        )
        self.learned_thresholds = {
            "red_r_min": t.red_r_min,
            "green_g_max": t.green_g_max,
            "blue_b_max": t.blue_b_max,
            "green_g_min": t.green_g_min,
            "red_r_max": t.red_r_max,
        }
        return t


def _median_channel(samples: list[list[int]], channel: int) -> float:
    vals = [s[channel] for s in samples if len(s) > channel]
    return float(statistics.median(vals)) if vals else 0.0


def _iso_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
