# -*- coding: utf-8 -*-
"""SAP window title / rect / fractional coordinate math. No policy."""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from typing import Any

__all__ = [
    "Rect",
    "frac_to_screen",
    "parse_op_from_title",
    "title_matches",
    "title_is_detail",
    "title_is_list_ok",
    "get_foreground_title",
    "get_foreground_rect",
    "get_softproviding_rect",
    "ensure_dpi_aware",
]


@dataclass(frozen=True)
class Rect:
    L: int
    T: int
    W: int
    H: int

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Rect":
        return cls(
            L=int(d["L"]),
            T=int(d["T"]),
            W=int(d["W"]),
            H=int(d["H"]),
        )

    def as_dict(self) -> dict[str, int]:
        return {"L": self.L, "T": self.T, "W": self.W, "H": self.H}


def frac_to_screen(rect: Rect | dict[str, int], fx: float, fy: float) -> tuple[int, int]:
    """Map window-relative fractions to absolute screen pixels."""
    if isinstance(rect, dict):
        rect = Rect.from_dict(rect)
    if rect.W <= 0 or rect.H <= 0:
        raise ValueError("invalid rect dimensions")
    x = rect.L + int(rect.W * fx)
    y = rect.T + int(rect.H * fy)
    return x, y


_OP_RE = re.compile(r"PDA\s*(\d+)", re.IGNORECASE)


def parse_op_from_title(title: str | None) -> str | None:
    if not title:
        return None
    m = _OP_RE.search(title)
    return m.group(1) if m else None


def title_matches(title: str | None, must_contain: str) -> bool:
    if not title or not must_contain:
        return False
    return must_contain.lower() in title.lower()


def title_is_detail(title: str | None, detail_substr: str = "Operación PDA") -> bool:
    """Detail screen heuristic — accent-tolerant (Operaci)."""
    if not title:
        return False
    low = title.lower()
    # Accent-tolerant: "operaci" matches Operación / Operacion
    if "operaci" in low and "pda" in low:
        return True
    if detail_substr and detail_substr.lower() in low:
        return True
    return False


def title_is_list_ok(title: str | None, must_contain: str = "Softproviding Core") -> bool:
    return title_matches(title, must_contain)


def ensure_dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def get_foreground_title() -> str:
    """Live Win32 foreground title. Empty string if unavailable."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd) + 1
    buf = ctypes.create_unicode_buffer(length)
    user32.GetWindowTextW(hwnd, buf, length)
    return buf.value or ""


def get_foreground_rect() -> Rect | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = int(rect.right - rect.left)
    h = int(rect.bottom - rect.top)
    if w <= 0 or h <= 0:
        return None
    return Rect(L=int(rect.left), T=int(rect.top), W=w, H=h)


def get_softproviding_rect(
    title: str | None,
    must_contain: str = "Softproviding Core",
    *,
    rect_fn=None,
) -> Rect | None:
    """Return foreground rect only when title matches Softproviding gate.

    Prevents critical clicks when focus/title is lost. ``rect_fn`` is
    injectable for offline tests (defaults to get_foreground_rect).
    """
    if not title_matches(title, must_contain):
        return None
    fn = rect_fn or get_foreground_rect
    return fn()
