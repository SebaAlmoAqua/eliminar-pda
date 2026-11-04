# -*- coding: utf-8 -*-
"""Calibrate Anular button → Proyecto ML/configs/calibration.json."""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

# Allow running as script: python bot/calibrate_cli.py
_BOT_DIR = Path(__file__).resolve().parent
_ML_ROOT = _BOT_DIR.parent
_REPO_ROOT = _ML_ROOT.parent
if str(_ML_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ROOT))

from bot.sap_window import ensure_dpi_aware, frac_to_screen  # noqa: E402


def _find_softproviding_rect() -> dict | None:
    """Find Softproviding Core window rect via Win32 enum."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    results: list[dict] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd: int, _: int) -> bool:
        if not ctypes.windll.user32.IsWindowVisible(hwnd):
            return True
        ln = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        if ln == 0:
            return True
        buf = ctypes.create_unicode_buffer(ln + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, ln + 1)
        title = buf.value or ""
        if "Softproviding" not in title:
            return True
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        results.append(
            {
                "title": title,
                "L": int(rect.left),
                "T": int(rect.top),
                "W": int(rect.right - rect.left),
                "H": int(rect.bottom - rect.top),
            }
        )
        return True

    ctypes.windll.user32.EnumWindows(enum_cb, 0)
    if not results:
        return None
    return max(results, key=lambda r: r["W"] * r["H"])


def build_calibration(
    mx: int,
    my: int,
    sap: dict,
    *,
    existing: dict | None = None,
) -> dict:
    """Pure builder — testable without pyautogui."""
    fx = (mx - sap["L"]) / sap["W"]
    fy = (my - sap["T"]) / sap["H"]
    base = dict(existing or {})
    cal = {
        **base,
        "calib_id": base.get("calib_id")
        or f"plant-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
        "captured_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "label": "Anular button",
        "method": "user hovered mouse; calibrate_cli.py",
        "frac_xy": {"fx": round(fx, 4), "fy": round(fy, 4)},
        "screen_xy": {"x": mx, "y": my},
        "window_rel_xy": {"x": mx - sap["L"], "y": my - sap["T"]},
        "sap_window": {
            "L": sap["L"],
            "T": sap["T"],
            "W": sap["W"],
            "H": sap["H"],
        },
        "window_notes": {
            **(base.get("window_notes") or {}),
            "title_contains": "Softproviding Core",
            "last_rect": {
                "L": sap["L"],
                "T": sap["T"],
                "W": sap["W"],
                "H": sap["H"],
            },
            "last_title": sap.get("title"),
        },
        "safety": base.get("safety")
        or {
            "prefer_frac_over_screen": True,
            "do_not_click": ["Finalizar", "back chevron", "unrelated toolbar"],
        },
    }
    if "go_to_list_frac" not in cal:
        cal["go_to_list_frac"] = {"fx": 0.12, "fy": 0.50}
    return cal


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate Anular → ML calibration.json")
    parser.add_argument(
        "--out",
        type=Path,
        default=_ML_ROOT / "configs" / "calibration.json",
        help="Output calibration.json path",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print calibration dict only (needs --x/--y/--rect)",
    )
    parser.add_argument("--x", type=int, default=None)
    parser.add_argument("--y", type=int, default=None)
    parser.add_argument(
        "--rect",
        type=str,
        default=None,
        help='JSON rect {"L":..,"T":..,"W":..,"H":..}',
    )
    args = parser.parse_args(argv)

    ensure_dpi_aware()

    existing = None
    if args.out.is_file():
        existing = json.loads(args.out.read_text(encoding="utf-8"))

    if args.rect:
        sap = json.loads(args.rect)
    else:
        sap = _find_softproviding_rect()
        if not sap:
            print(
                "ERROR: Softproviding window not found. "
                "Open SAP Softproviding Core first.",
                file=sys.stderr,
            )
            return 1

    if args.x is not None and args.y is not None:
        mx, my = args.x, args.y
    elif args.dry_run:
        print("ERROR: --dry-run requires --x and --y", file=sys.stderr)
        return 2
    else:
        print("=" * 50)
        print("CALIBRATION — PDA VOID (Proyecto ML)")
        print("=" * 50)
        print(
            f"SAP window: ({sap['L']},{sap['T']}) {sap['W']}x{sap['H']}"
        )
        input(
            "\n1) Open a PDA detail in SAP.\n"
            "2) Hover mouse over ANULAR (do not click).\n"
            "3) Press ENTER when ready..."
        )
        time.sleep(0.5)
        import pyautogui

        mx, my = pyautogui.position()

    cal = build_calibration(mx, my, sap, existing=existing)
    # sanity: frac maps back near mouse
    sx, sy = frac_to_screen(cal["sap_window"], cal["frac_xy"]["fx"], cal["frac_xy"]["fy"])
    cal["verify_screen_xy"] = {"x": sx, "y": sy}

    if args.dry_run:
        print(json.dumps(cal, indent=2, ensure_ascii=False))
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cal, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved: {args.out}")
    print(f"Screen: ({mx}, {my})  frac: ({cal['frac_xy']['fx']}, {cal['frac_xy']['fy']})")
    print("CALIBRATION COMPLETE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
