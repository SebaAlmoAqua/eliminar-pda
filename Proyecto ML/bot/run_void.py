# -*- coding: utf-8 -*-
"""Level 0 PDA void entrypoint — config + FSM + actions + capture + audit."""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

_BOT_DIR = Path(__file__).resolve().parent
_ML_ROOT = _BOT_DIR.parent
_REPO_ROOT = _ML_ROOT.parent
if str(_ML_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ROOT))

from bot.capture.factory import (  # noqa: E402
    CaptureError,
    CaptureFactory,
    default_region_screenshot_fn,
)
from bot.color_detect import (  # noqa: E402
    ColorProfile,
    ColorThresholds,
    is_row_green,
    is_row_red,
    sample_row_pixel,
)
from bot.controller.actions import (  # noqa: E402
    ActionDriver,
    NullDriver,
    PyAutoGuiDriver,
    execute,
    safe_execute,
)
from bot.controller.allowlist import Allowlist, ExcelData, classify_xlsx_files, load_allowlist, load_ops_from_xlsx, load_workbook_data  # noqa: E402
from bot.controller.fsm import (  # noqa: E402
    Event,
    FsmConfig,
    State,
    can_anular,
    initial_context,
    transition,
)
from bot.logging_audit import AuditLog, reconstruct_summary  # noqa: E402
from bot.sap_window import (  # noqa: E402
    Rect,
    ensure_dpi_aware,
    frac_to_screen,
    get_foreground_rect,
    get_foreground_title,
    get_softproviding_rect,
    parse_op_from_title,
    title_is_detail,
    title_is_list_ok,
)
from bot.etl_exporter import EtlExporter  # noqa: E402
from bot.layout_learner import LayoutLearner  # noqa: E402
from bot.timing_profile import TimingProfile  # noqa: E402

# Reverse mapping: timing dict key → operation name for adaptive timing
_SLEEP_KEY_TO_OP: dict[str, str] = {
    v: k for k, v in TimingProfile.OPERATION_KEYS.items()
}

logger = logging.getLogger(__name__)

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore

# Exit code map for main() / operators (see docs/RUNBOOK.md)
# 0 = success / normal end / no_detail batch end
# 1 = fatal preflight (missing calib / empty allowlist)
# 2 = capture_required_fail
# 3 = off_allowlist | title_mismatch
# 4 = abort | unexpected_popup | no_sap_rect | focus_lost
# 5 = other STOP reasons
_EXIT_CAPTURE = 2
_EXIT_POLICY = 3
_EXIT_FOCUS = 4
_EXIT_OTHER_STOP = 5

ROW_MODE_ANCHOR0 = "anchor_is_row0"
ROW_MODE_LEGACY = "legacy_skip_anchor"
DEFAULT_ROW_INDEX_MODE = ROW_MODE_ANCHOR0


@dataclass
class RuntimeConfig:
    raw: dict[str, Any]
    repo_root: Path
    ml_root: Path
    config_id: str
    batch_size: int
    row_h: int
    retries: int
    confidence_floor: float
    capture_enabled: bool
    capture_required: bool
    wa: Path
    we: Path
    calibration: Path
    captures: Path
    logs: Path
    title_must_contain: str
    detail_title_substr: str
    go_to_list_frac: tuple[float, float]
    color_mode: str
    timing: dict[str, float]
    wa_we_dir: Path | None = None
    popup_keywords: tuple[str, ...] = ()
    row_index_mode: str = DEFAULT_ROW_INDEX_MODE
    auto_scroll: bool = True
    scroll_max: int = 5
    recovery_enabled: bool = False  # True in config.yaml for prod
    color_detection_enabled: bool = False
    color_learn_mode: bool = True
    color_sample_x_frac: float = 0.5573
    color_thresholds: ColorThresholds = field(default_factory=ColorThresholds)
    color_profile_path: Path = field(default_factory=lambda: Path("Proyecto ML/configs/color_profile.json"))
    adaptive_timing_enabled: bool = False
    adaptive_timing_config: dict = field(default_factory=dict)
    timing_profile_path: Path = field(default_factory=lambda: Path("Proyecto ML/configs/timing_profile.json"))
    etl_enabled: bool = False
    etl_endpoint: str = ""
    etl_timeout_s: int = 10


def resolve_path(repo_root: Path, p: str | Path) -> Path:
    path = Path(p)
    if path.is_absolute():
        return path
    return (repo_root / path).resolve()


def _parse_color_thresholds(cd_section: dict | None) -> ColorThresholds:
    thr = (cd_section or {}).get("thresholds") or {}
    return ColorThresholds(
        red_r_min=int(thr.get("red_r_min", 150)),
        green_g_max=int(thr.get("green_g_max", 100)),
        blue_b_max=int(thr.get("blue_b_max", 100)),
        green_g_min=int(thr.get("green_g_min", 100)),
        red_r_max=int(thr.get("red_r_max", 100)),
    )


def load_runtime_config(
    config_path: Path | None = None,
    repo_root: Path | None = None,
) -> RuntimeConfig:
    repo_root = repo_root or _REPO_ROOT
    ml_root = repo_root / "Proyecto ML"
    config_path = config_path or (ml_root / "configs" / "config.yaml")
    if yaml is None:
        raise RuntimeError("PyYAML required: pip install pyyaml")
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    ctrl = raw.get("controller") or {}
    paths = raw.get("paths") or {}
    sap = raw.get("sap") or {}
    timing = raw.get("timing") or {}
    color = raw.get("color_stub") or {}
    gtl = sap.get("go_to_list_frac") or {"fx": 0.12, "fy": 0.50}
    kws = sap.get("popup_keywords") or []
    row_mode = str(ctrl.get("row_index_mode") or DEFAULT_ROW_INDEX_MODE)
    return RuntimeConfig(
        raw=raw,
        repo_root=repo_root,
        ml_root=ml_root,
        config_id=str(raw.get("config_id") or "unknown"),
        batch_size=int(ctrl.get("batch_size", 15)),
        row_h=int(ctrl.get("row_h", 32)),
        retries=int(ctrl.get("retries", 2)),
        confidence_floor=float(ctrl.get("confidence_floor", 0.0)),
        capture_enabled=bool(ctrl.get("capture_enabled", True)),
        capture_required=bool(ctrl.get("capture_required", True)),
        wa=resolve_path(repo_root, paths.get("wa", "")),
        we=resolve_path(repo_root, paths.get("we", "")),
        wa_we_dir=resolve_path(repo_root, paths["wa_we_dir"]) if "wa_we_dir" in paths else None,
        calibration=resolve_path(
            repo_root, paths.get("calibration", "Proyecto ML/configs/calibration.json")
        ),
        captures=resolve_path(repo_root, paths.get("captures", "Proyecto ML/captures")),
        logs=resolve_path(repo_root, paths.get("logs", "Proyecto ML/logs")),
        title_must_contain=str(sap.get("title_must_contain") or "Softproviding Core"),
        detail_title_substr=str(sap.get("detail_title_substr") or "Operación PDA"),
        go_to_list_frac=(float(gtl.get("fx", 0.12)), float(gtl.get("fy", 0.50))),
        color_mode=str(color.get("mode") or "pass_through"),
        timing={k: float(v) for k, v in timing.items()},
        popup_keywords=tuple(str(k).lower() for k in kws),
        row_index_mode=row_mode,
        auto_scroll=bool(ctrl.get("auto_scroll", True)),
        scroll_max=int(ctrl.get("scroll_max", 5)),
        recovery_enabled=bool(ctrl.get("recovery_enabled", True)),
        color_detection_enabled=bool((raw.get("color_detection") or {}).get("enabled", False)),
        color_learn_mode=bool((raw.get("color_detection") or {}).get("learn_mode", True)),
        color_sample_x_frac=float((raw.get("color_detection") or {}).get("sample_x_frac", 0.5573)),
        color_thresholds=_parse_color_thresholds(raw.get("color_detection")),
        color_profile_path=resolve_path(
            repo_root,
            (raw.get("color_detection") or {}).get(
                "profile_path", "Proyecto ML/configs/color_profile.json"
            ),
        ),
        adaptive_timing_enabled=bool((raw.get("adaptive_timing") or {}).get("enabled", False)),
        adaptive_timing_config={
            "default_wait": float((raw.get("adaptive_timing") or {}).get("default_wait", 0.5)),
            "min_wait_s": float((raw.get("adaptive_timing") or {}).get("min_wait_s", 0.1)),
            "max_wait_s": float((raw.get("adaptive_timing") or {}).get("max_wait_s", 5.0)),
        },
        timing_profile_path=resolve_path(
            repo_root,
            (raw.get("adaptive_timing") or {}).get(
                "profile_path", "Proyecto ML/configs/timing_profile.json"
            ),
        ),
        etl_enabled=bool((raw.get("etl") or {}).get("enabled", False)),
        etl_endpoint=str((raw.get("etl") or {}).get("endpoint_url", "")),
        etl_timeout_s=int((raw.get("etl") or {}).get("timeout", 10)),
    )


def load_calibration(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _archive_excel(data: ExcelData, label: str, repo_root: Path) -> None:
    """Copy workbook to archive/{date_min}_to_{date_max}/ after successful load.

    Copy-only (shutil.copy2) — the original file stays in place so the user
    can edit and re-run. If date range is None → skip with warning.
    If destination file exists → append timestamp suffix.
    """
    if data.date_min is None or data.date_max is None:
        logger.warning("Skipping archive for %s: no date range", label)
        return

    dest_dir = repo_root / "archive" / f"{data.date_min}_to_{data.date_max}"
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest = dest_dir / data.path.name
    if dest.exists():
        ts = datetime.now().strftime("_%H%M%S")
        stem = data.path.stem
        dest = dest_dir / f"{stem}{ts}{data.path.suffix}"

    try:
        shutil.copy2(str(data.path), str(dest))
    except OSError:
        logger.error("Failed to archive %s: %s", label, data.path, exc_info=True)


def exit_code_for_summary(summary: dict[str, Any] | None) -> int:
    """Map run summary → process exit code.

    0 = success / normal end / no_detail batch end
    2 = capture_required_fail
    3 = off_allowlist | title_mismatch
    4 = abort | unexpected_popup | no_sap_rect | focus_lost
    5 = other STOP
    """
    if not summary:
        return _EXIT_OTHER_STOP
    reason = summary.get("reason")
    final = summary.get("final_state")
    if final != State.STOP.value and final != "STOP":
        return 0
    if reason in {None, "no_detail"}:
        return 0
    if reason == "capture_required_fail":
        return _EXIT_CAPTURE
    if reason in {"off_allowlist", "title_mismatch"}:
        return _EXIT_POLICY
    if reason in {
        "abort",
        "unexpected_popup",
        "no_sap_rect",
        "focus_lost",
    }:
        return _EXIT_FOCUS
    return _EXIT_OTHER_STOP


def row_target_y(
    anchor_y: int,
    row_index: int,
    row_h: int,
    mode: str = DEFAULT_ROW_INDEX_MODE,
) -> int:
    """Compute list-row click Y from anchor.

    anchor_is_row0 (default, RUNBOOK): mouse on first row to void → Y = ay + i*h
    legacy_skip_anchor: first void at ay + 1*h (old deploy offset)
    """
    if mode == ROW_MODE_ANCHOR0:
        return int(anchor_y + row_index * row_h)
    if mode == ROW_MODE_LEGACY:
        return int(anchor_y + (row_index + 1) * row_h)
    raise ValueError(f"unknown row_index_mode: {mode}")


def title_looks_like_unexpected_popup(
    title: str | None,
    keywords: tuple[str, ...] | list[str],
) -> bool:
    """True if title suggests a modal/warning (not normal Softproviding detail/list)."""
    if not title or not keywords:
        return False
    low = title.lower()
    # Normal SAP Softproviding titles are not popups even if they contain "anular"
    if "softproviding" in low and ("operaci" in low or "pda" in low or "core" in low):
        # still flag explicit warning/mensaje/aviso overlays
        overlay = ("warning", "aviso", "mensaje", "confirm", "error", "dialog")
        if not any(k in low for k in overlay):
            return False
    return any(str(k).lower() in low for k in keywords if k)


class VoidRunner:
    """Drives FSM + chrome + capture. Injectable I/O for offline tests."""

    def __init__(
        self,
        rt: RuntimeConfig,
        allowlist: Allowlist,
        calib: dict[str, Any],
        *,
        driver: ActionDriver | None = None,
        title_fn: Callable[[], str] | None = None,
        rect_fn: Callable[[], Rect | None] | None = None,
        screenshot_fn: Callable[[Path], None] | None = None,
        color_fn: Callable[[int, int], tuple[int, int, int]] | None = None,
        color_profile: ColorProfile | None = None,
        timing_profile: TimingProfile | None = None,
        anchor: tuple[int, int] | None = None,
        dry_run: bool = False,
        auto_reanchor: bool = False,
        max_rows: int | None = None,
    ) -> None:
        self.rt = rt
        self.allowlist = allowlist
        self.calib = calib
        self.dry_run = dry_run
        self.auto_reanchor = auto_reanchor
        self.max_rows = max_rows if max_rows is not None else rt.batch_size
        self.driver = driver or (NullDriver() if dry_run else PyAutoGuiDriver())
        self.title_fn = title_fn or get_foreground_title
        self.rect_fn = rect_fn or get_foreground_rect
        self.color_fn = color_fn
        self.timing_profile = timing_profile
        self._pending_sample: tuple[int, int, int] | None = None
        if color_profile is None and rt.color_learn_mode:
            self.color_profile = ColorProfile(rt.color_profile_path)
        else:
            self.color_profile = color_profile
        self.anchor = anchor
        self.fsm_cfg = FsmConfig(
            batch_size=rt.batch_size,
            confidence_floor=rt.confidence_floor,
            capture_required=rt.capture_required,
        )
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.audit = AuditLog(rt.logs / f"audit_{run_id}.jsonl")
        # Live default: region grab. Dry-run default: solid PNG (never 1x1).
        shot = screenshot_fn
        if shot is None:
            shot = self._live_screenshot if not dry_run else self._dry_screenshot
        self.factory = CaptureFactory(
            rt.captures,
            run_id=run_id,
            calib_id=str(calib.get("calib_id") or ""),
            config_id=rt.config_id,
            enabled=rt.capture_enabled,
            required=rt.capture_required,
            screenshot_fn=shot,
            seed_roots=[
                rt.repo_root
                / "Automatizar-sap"
                / "eliminacion-sap"
                / "_eda_profile"
                / "iter"
            ],
        )
        self.ctx = initial_context(self.fsm_cfg)
        self._last_allowed: tuple[str, ...] = ()
        self.scroll_count: int = 0

    def _dry_screenshot(self, path: Path) -> None:
        """Offline evidence stub — valid PNG above min size (not 1x1)."""
        import struct
        import zlib

        w = h = 64
        # Noisy rows so zlib does not shrink below min_bytes
        raw = bytearray()
        for y in range(h):
            raw.append(0)
            for x in range(w):
                raw.extend(((x * 3 + y) & 255, (y * 5) & 255, (x + y) & 255))
        compressed = zlib.compress(bytes(raw), 1)

        def chunk(tag: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", compressed)
            + chunk(b"IEND", b"")
        )

    def _live_screenshot(self, path: Path) -> None:
        title = self.title_fn()
        rect = get_softproviding_rect(
            title,
            self.rt.title_must_contain,
            rect_fn=self.rect_fn,
        )
        bbox = None
        if rect is not None:
            bbox = (rect.L, rect.T, rect.L + rect.W, rect.T + rect.H)
        default_region_screenshot_fn(bbox)(path)

    def _sleep(self, key: str, default: float = 0.0) -> None:
        if self.dry_run:
            return
        start = time.monotonic()
        time.sleep(self.rt.timing.get(key, default))
        if self.timing_profile is not None:
            elapsed = time.monotonic() - start
            op = _SLEEP_KEY_TO_OP.get(key)
            if op:
                self.timing_profile.record(op, elapsed)

    def _anular_xy(self, rect: Rect) -> tuple[int, int]:
        fx = float(self.calib["frac_xy"]["fx"])
        fy = float(self.calib["frac_xy"]["fy"])
        return frac_to_screen(rect, fx, fy)

    def _list_xy(self, rect: Rect) -> tuple[int, int]:
        fx, fy = self.rt.go_to_list_frac
        g = self.calib.get("go_to_list_frac")
        if g:
            fx, fy = float(g.get("fx", fx)), float(g.get("fy", fy))
        return frac_to_screen(rect, fx, fy)

    def _capture(self, state: str, **kw: Any) -> None:
        try:
            self.factory.capture(state, **kw)
        except CaptureError as exc:
            self.audit.emit(
                "capture_fail",
                status="stop",
                reason="capture_required_fail",
                fsm_state=state,
                error=str(exc),
            )
            res = transition(self.ctx, Event.CAPTURE_FAIL, cfg=self.fsm_cfg)
            self.ctx = res.context
            raise

    def _step(self, event: Event, **kw: Any):
        res = transition(self.ctx, event, cfg=self.fsm_cfg, **kw)
        self.ctx = res.context
        self._last_allowed = res.allowed_actions
        return res

    def _safe_chrome(
        self,
        action: str,
        *,
        x: int | None = None,
        y: int | None = None,
        allowed: tuple[str, ...] | None = None,
    ) -> None:
        acts = allowed if allowed is not None else self._last_allowed
        safe_execute(
            action,
            self.driver,
            allowed_actions=acts,
            can_anular_flag=can_anular(self.ctx),
            x=x,
            y=y,
        )

    def _bound_rect(self, title: str | None) -> Rect | None:
        return get_softproviding_rect(
            title,
            self.rt.title_must_contain,
            rect_fn=self.rect_fn,
        )

    def _check_popup_or_stop(self, title: str) -> bool:
        """If unexpected popup → STOP. Returns True if stopped."""
        if title_looks_like_unexpected_popup(title, self.rt.popup_keywords):
            self._step(Event.POPUP_UNEXPECTED, title=title)
            self.audit.emit(
                "stop",
                status="stop",
                reason="unexpected_popup",
                fsm_state=State.STOP.value,
                window_title=title,
            )
            return True
        return False

    def run(self) -> dict[str, Any]:
        ensure_dpi_aware()
        self.audit.emit("run_start", fsm_state=State.INICIO.value)

        # INICIO → VERIFY_SCREEN
        self._step(Event.START)
        title = self.title_fn()
        if not title_is_list_ok(title, self.rt.title_must_contain):
            # Policy stop first — do not let capture fail overwrite reason
            self._step(Event.TITLE_BAD, title=title)
            try:
                self.factory.capture(
                    State.VERIFY_SCREEN.value,
                    status="stop",
                    reason="title_mismatch",
                    window_title=title,
                )
            except CaptureError:
                pass
            self.audit.emit(
                "stop",
                status="stop",
                reason="title_mismatch",
                fsm_state=State.STOP.value,
                window_title=title,
            )
            return self._finish()

        self._step(Event.TITLE_OK, title=title)
        try:
            self._capture(State.VERIFY_SCREEN.value, status="ok", window_title=title)
        except CaptureError:
            return self._finish()

        if self.anchor is None:
            if hasattr(self.driver, "position"):
                self.anchor = self.driver.position()
            else:
                self.anchor = (0, 0)
        ax, ay = self.anchor

        rows_done = 0
        while rows_done < self.max_rows and self.ctx.state != State.STOP:
            if self.ctx.state == State.RE_ANCHOR_PAUSE:
                self.audit.emit("reanchor_pause", status="ok", reason="batch_size")
                # Auto-scroll: Page Down + re-anchor from calibration
                if self.rt.auto_scroll and self.scroll_count < self.rt.scroll_max:
                    title = self.title_fn()
                    if not title_is_list_ok(title, self.rt.title_must_contain):
                        print("Auto-scroll blocked — not in list view", file=sys.stderr)
                        self._step(Event.RE_ANCHOR_DONE)
                        continue
                    # Use execute directly (page_down doesn't need FSM gating)
                    execute("page_down", self.driver)
                    time.sleep(1.5)
                    rect = self.rect_fn()
                    cal = self.calib.get("list_row", {})
                    if cal and rect:
                        fx = cal.get("list_anchor_frac_xy", {}).get("fx", 0.1917)
                        fy = cal.get("list_anchor_frac_xy", {}).get("fy", 0.5954)
                        self.anchor = (int(rect.W * fx), int(rect.H * fy))
                        ax, ay = self.anchor
                    self.scroll_count += 1
                    self.audit.emit("auto_scroll", scroll_count=self.scroll_count)
                    self._step(Event.RE_ANCHOR_DONE)
                    continue
                if self.auto_reanchor or self.dry_run:
                    self._step(Event.RE_ANCHOR_DONE)
                    continue
                print("\n=== RE-ANCHOR REQUIRED ===")
                print("Reposition mouse on next green PDA row, then press ENTER.")
                if not self.dry_run:
                    input()
                    if hasattr(self.driver, "position"):
                        self.anchor = self.driver.position()
                        ax, ay = self.anchor
                self._step(Event.RE_ANCHOR_DONE)
                continue

            if self.ctx.state == State.INICIO:
                break
            if self.ctx.state == State.STOP:
                break

            target_y = row_target_y(
                ay, rows_done, self.rt.row_h, self.rt.row_index_mode
            )

            res = self._step(Event.ROW_READY)
            self._pending_sample = None
            if self.color_profile is not None and (
                self.color_fn is not None
                or self.rt.color_detection_enabled
                or self.rt.color_learn_mode
            ):
                title_c = self.title_fn()
                rect_c = self._bound_rect(title_c)
                if rect_c is not None:
                    _col, _rgb = self._check_row_color(rect_c, target_y)
                    self._pending_sample = _rgb
                    if (
                        self.rt.color_detection_enabled
                        and _col == "red"
                        and self.scroll_count < self.rt.scroll_max
                    ):
                        self.audit.emit(
                            "skip", status="skip", reason="red_row", y=target_y
                        )
                        execute("page_down", self.driver)
                        time.sleep(1.5)
                        self.scroll_count += 1
                        cal = self.calib.get("list_row", {})
                        if cal and rect_c:
                            fx = cal.get("list_anchor_frac_xy", {}).get("fx", 0.1917)
                            fy = cal.get("list_anchor_frac_xy", {}).get("fy", 0.5954)
                            self.anchor = (int(rect_c.W * fx), int(rect_c.H * fy))
                            ax, ay = self.anchor
                        continue
            try:
                self._safe_chrome(
                    "select",
                    x=ax,
                    y=target_y,
                    allowed=res.allowed_actions or ("select", "dblclick"),
                )
                self._sleep("after_select_s", 0.3)
                self._safe_chrome(
                    "dblclick",
                    x=ax,
                    y=target_y,
                    allowed=res.allowed_actions or ("select", "dblclick"),
                )
                self._sleep("after_dblclick_s", 1.2)
            except Exception as exc:
                self.audit.emit("action_error", status="stop", reason=str(exc))
                self._step(Event.ABORT)
                break

            title = self.title_fn()
            if self._check_popup_or_stop(title):
                return self._finish()

            detail_ok = title_is_detail(title, self.rt.detail_title_substr)
            if not detail_ok:
                for _ in range(self.rt.retries):
                    try:
                        self._safe_chrome(
                            "select",
                            x=ax,
                            y=target_y + 16,
                            allowed=("select", "dblclick"),
                        )
                        self._safe_chrome(
                            "dblclick",
                            x=ax,
                            y=target_y + 16,
                            allowed=("select", "dblclick"),
                        )
                        self._sleep("after_dblclick_s", 1.2)
                    except Exception:
                        break
                    title = self.title_fn()
                    if self._check_popup_or_stop(title):
                        return self._finish()
                    if title_is_detail(title, self.rt.detail_title_substr):
                        detail_ok = True
                        break

            if not detail_ok:
                self._step(Event.DETAIL_FAIL, title=title)
                self._safe_go_list()
                try:
                    self._capture(
                        State.LOG.value,
                        status="skip",
                        reason="no_detail",
                        window_title=title,
                    )
                except CaptureError:
                    return self._finish()
                self.audit.emit(
                    "skip",
                    status="skip",
                    reason="no_detail",
                    fsm_state=State.LOG.value,
                    window_title=title,
                )
                self._advance_after_log()
                rows_done += 1
                continue

            op = parse_op_from_title(title)
            self._step(Event.DETAIL_OK, op=op, title=title)

            if self.rt.color_mode == "skip_red_stub" and self._is_red_stub(op):
                self._step(Event.COLOR_SKIP, op=op)
                self._safe_go_list()
                self.audit.emit(
                    "skip",
                    status="skip",
                    reason="red_skip",
                    op=op,
                    fsm_state=State.LOG.value,
                )
                self._advance_after_log()
                rows_done += 1
                continue
            self._step(Event.COLOR_OK, op=op)

            on_list = self.allowlist.contains(op)
            if not on_list:
                try:
                    self._capture(
                        State.VALIDAR_ALLOWLIST.value,
                        op=op,
                        status="stop",
                        reason="off_allowlist",
                        window_title=title,
                    )
                except CaptureError:
                    return self._finish()
                self._step(Event.ALLOWLIST_FAIL, op=op, allowlisted=False)
                self._safe_go_list()
                self.audit.emit(
                    "stop",
                    status="stop",
                    reason="off_allowlist",
                    op=op,
                    fsm_state=State.STOP.value,
                )
                return self._finish()

            # Re-check title/popup before arming Anular
            title = self.title_fn()
            if self._check_popup_or_stop(title):
                self._safe_go_list()
                return self._finish()

            try:
                self._capture(
                    State.CLICK_ANULAR.value,
                    op=op,
                    status="ok",
                    window_title=title,
                )
            except CaptureError:
                return self._finish()

            res = self._step(Event.ALLOWLIST_OK, op=op, allowlisted=True)

            # Focus / Softproviding rect gate before critical click
            title = self.title_fn()
            if self._check_popup_or_stop(title):
                self._safe_go_list()
                return self._finish()
            if not title_is_list_ok(title, self.rt.title_must_contain) and not title_is_detail(
                title, self.rt.detail_title_substr
            ):
                self.audit.emit(
                    "stop", status="stop", reason="focus_lost", op=op, window_title=title
                )
                self._step(Event.ABORT)
                self.ctx.reason = "focus_lost"
                self.ctx.status = "stop"
                return self._finish()

            rect = self._bound_rect(title)
            if rect is None:
                self.audit.emit(
                    "stop", status="stop", reason="no_sap_rect", op=op
                )
                self._step(Event.ABORT)
                self.ctx.reason = "no_sap_rect"
                self.ctx.status = "stop"
                return self._finish()

            ax_an, ay_an = self._anular_xy(rect)
            # Save pre-click title for recovery comparison
            pre_anular_title = self.title_fn() if self.rt.recovery_enabled else None
            try:
                self._safe_chrome(
                    "anular",
                    x=ax_an,
                    y=ay_an,
                    allowed=res.allowed_actions or ("anular",),
                )
                self._sleep("after_anular_s", 2.5)
                # Recovery: if title did NOT change, the click didn't trigger a void
                if self.rt.recovery_enabled and pre_anular_title is not None:
                    post_title = self.title_fn()
                    if post_title == pre_anular_title:
                        self.audit.emit(
                            "skip", op=op, status="skip", reason="non_voidable"
                        )
                        if (
                            self._pending_sample is not None
                            and self.color_profile is not None
                        ):
                            self.color_profile.append_sample(
                                self._pending_sample, "red"
                            )
                            self._pending_sample = None
                        # Walk FSM through CONFIRMAR → LOG so state is correct
                        self.ctx.status = "skip"  # mark as skip, not voided
                        self._step(Event.ANULAR_DONE, op=op)
                        self._step(Event.CONFIRM_DONE, op=op)
                        self._safe_go_list()
                        self._advance_after_log()
                        rows_done += 1
                        continue
            except Exception as exc:
                self.audit.emit(
                    "action_error", status="stop", reason=str(exc), op=op
                )
                self._step(Event.ABORT)
                return self._finish()

            self._step(Event.ANULAR_DONE, op=op)
            try:
                self._safe_chrome("enter", allowed=("enter",))
                self._sleep("after_enter_s", 1.0)
            except Exception:
                pass
            self._step(Event.CONFIRM_DONE, op=op)
            self._safe_go_list()
            if (
                self._pending_sample is not None
                and self.color_profile is not None
            ):
                self.color_profile.append_sample(self._pending_sample, "green")
                self._pending_sample = None
            self.audit.emit(
                "voided",
                status="ok",
                op=op,
                fsm_state=State.LOG.value,
                y=target_y,
            )
            try:
                self._capture(State.LOG.value, op=op, status="ok", window_title=title)
            except CaptureError:
                return self._finish()
            self._advance_after_log()
            rows_done += 1

        return self._finish()

    def _is_red_stub(self, op: str | None) -> bool:
        return False

    def _check_row_color(self, rect, target_y: int) -> tuple[str, tuple]:
        """Sample pixel at OP column and classify red / green / unknown.

        Returns (classification, rgb).
        Production uses self.color_fn (PIL.ImageGrab-based) or sample_row_pixel.
        Tests inject color_fn returning fixed RGB values.
        """
        x_frac = self.rt.color_sample_x_frac
        # Use injected color_fn if available, else sample via ImageGrab
        if self.color_fn is not None:
            x = int(rect.L + rect.W * x_frac)
            rgb = self.color_fn(x, target_y)
        else:
            rgb = sample_row_pixel(rect, x_frac, target_y)

        thresholds = self.rt.color_thresholds
        if self.color_profile is not None and self.color_profile.should_use_learned():
            thresholds = self.color_profile.compute_learned_thresholds()

        if is_row_red(rgb, thresholds):
            return ("red", rgb)
        if is_row_green(rgb, thresholds):
            return ("green", rgb)
        return ("unknown", rgb)

    def _safe_go_list(self) -> None:
        title = self.title_fn()
        rect = self._bound_rect(title)
        if rect is None:
            rect = self.rect_fn()
        if rect is None:
            if self.dry_run:
                rect = Rect(L=0, T=0, W=1000, H=1000)
            else:
                return
        x, y = self._list_xy(rect)
        try:
            # go_to_list often allowed on skip/stop recovery paths
            execute("go_to_list", self.driver, x=x, y=y)
            self._sleep("after_go_to_list_s", 0.5)
        except Exception:
            pass

    def _advance_after_log(self) -> None:
        self._step(Event.LOG_DONE)
        if (self.ctx.batch_index + 1) >= self.fsm_cfg.batch_size:
            self._step(Event.BATCH_EXHAUSTED)
        else:
            self._step(Event.NEXT_ROW)

    def _finish(self) -> dict[str, Any]:
        if self.color_profile is not None:
            self.color_profile.persist()
        if self.timing_profile is not None:
            self.timing_profile.save(self.rt.timing_profile_path)
        summary = reconstruct_summary(self.audit.events)
        summary["final_state"] = self.ctx.state.value
        summary["reason"] = self.ctx.reason
        summary["run_id"] = self.factory.run_id
        self.audit.emit(
            "run_end",
            status=self.ctx.status,
            reason=self.ctx.reason,
            fsm_state=self.ctx.state.value,
            **summary.get("counts", {}),
        )
        result_path = self.rt.logs / f"result_{self.factory.run_id}.json"
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        # ETL export (soft-fail, after result file — FS-ETL-004)
        if self.rt.etl_enabled:
            try:
                exporter = EtlExporter(
                    endpoint_url=self.rt.etl_endpoint,
                    timeout_s=self.rt.etl_timeout_s,
                    dry_run=self.dry_run,
                )
                _wa_data = getattr(self, "wa_data", None)
                _we_data = getattr(self, "we_data", None)
                envelope_kwargs: dict[str, Any] = dict(
                    audit_events=self.audit.events,
                    summary=summary,
                    color_profile=self.color_profile,
                    timing_profile=self.timing_profile,
                    calibration=self.calib,
                    runtime_config=self.rt.raw,
                    config_id=self.rt.config_id,
                )
                if _wa_data is not None:
                    envelope_kwargs["wa_data"] = _wa_data.rows
                if _we_data is not None:
                    envelope_kwargs["we_data"] = _we_data.rows
                envelope = exporter.build_envelope(**envelope_kwargs)
                exporter.send(envelope)
            except Exception:
                logger.warning("ETL export failed (soft-fail)", exc_info=True)
        return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Level 0 PDA void — Proyecto ML")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.yaml",
    )
    parser.add_argument("--dry-run", action="store_true", help="No OS clicks")
    parser.add_argument("--max-rows", type=int, default=None)
    parser.add_argument(
        "--anchor",
        type=str,
        default=None,
        help='Anchor "x,y" (default: current mouse)',
    )
    parser.add_argument(
        "--auto-reanchor",
        action="store_true",
        help="Skip interactive re-anchor pause (tests)",
    )
    parser.add_argument("--wa", type=Path, default=None, help="Override WA.xlsx path")
    parser.add_argument("--we", type=Path, default=None, help="Override WE.xlsx path")
    args = parser.parse_args(argv)

    rt = load_runtime_config(args.config)
    if args.wa is not None:
        rt.wa = resolve_path(rt.repo_root, args.wa)
    if args.we is not None:
        rt.we = resolve_path(rt.repo_root, args.we)
    if not rt.calibration.is_file():
        print(f"FATAL: calibration missing: {rt.calibration}", file=sys.stderr)
        print("Run: python bot/calibrate_cli.py", file=sys.stderr)
        return 1

    # Auto-detect WA/WE files from directory, or fall back to config paths
    _wa_excel: ExcelData | None = None
    _we_excel: ExcelData | None = None

    if rt.wa_we_dir and rt.wa_we_dir.is_dir():
        wa_files, we_files = classify_xlsx_files(rt.wa_we_dir)
        if wa_files or we_files:
            all_ops: list[str] = []
            for fp in wa_files:
                all_ops.extend(load_ops_from_xlsx(fp))
                try:
                    _wa_excel = load_workbook_data(str(fp))
                    _archive_excel(_wa_excel, "WA", rt.repo_root)
                except Exception as exc:
                    logger.error("Failed to load/archive WA %s: %s", fp, exc)
            for fp in we_files:
                all_ops.extend(load_ops_from_xlsx(fp))
                try:
                    _we_excel = load_workbook_data(str(fp))
                    _archive_excel(_we_excel, "WE", rt.repo_root)
                except Exception as exc:
                    logger.error("Failed to load/archive WE %s: %s", fp, exc)
            allow = Allowlist(ops=all_ops)
        else:
            # No WA/WE detected — fall back to config paths
            allow = load_allowlist(rt.wa, rt.we)
            try:
                _wa_excel = load_workbook_data(str(rt.wa)) if rt.wa.is_file() else None
            except Exception as exc:
                logger.error("Failed to load WA Excel %s: %s", rt.wa, exc)
            try:
                _we_excel = load_workbook_data(str(rt.we)) if rt.we.is_file() else None
            except Exception as exc:
                logger.error("Failed to load WE Excel %s: %s", rt.we, exc)
            if _wa_excel:
                _archive_excel(_wa_excel, "WA", rt.repo_root)
            if _we_excel:
                _archive_excel(_we_excel, "WE", rt.repo_root)
    else:
        allow = load_allowlist(rt.wa, rt.we)
        try:
            _wa_excel = load_workbook_data(str(rt.wa)) if rt.wa.is_file() else None
        except Exception as exc:
            logger.error("Failed to load WA Excel %s: %s", rt.wa, exc)
        try:
            _we_excel = load_workbook_data(str(rt.we)) if rt.we.is_file() else None
        except Exception as exc:
            logger.error("Failed to load WE Excel %s: %s", rt.we, exc)
        if _wa_excel:
            _archive_excel(_wa_excel, "WA", rt.repo_root)
        if _we_excel:
            _archive_excel(_we_excel, "WE", rt.repo_root)

    if len(allow) == 0:
        print("FATAL: empty allowlist (check WA/WE paths)", file=sys.stderr)
        return 1

    calib = load_calibration(rt.calibration)
    anchor = None
    if args.anchor:
        xs, ys = args.anchor.split(",")
        anchor = (int(xs), int(ys))

    # A: LayoutLearner — auto-calibrate SAP window at startup
    learner = LayoutLearner(
        calib=calib,
        config=rt.raw.get("layout_learning", {}),
    )
    result = learner.calibrate()
    if result.fallback_used:
        print("WARN: SAP window not detected — using existing calibration", file=sys.stderr)
    if result.changed:
        print(f"INFO: calibration updated — window rect={result.calibration.get('sap_window')}")
    calib = result.calibration

    print(f"=== Proyecto ML PDA VOID — batch={rt.batch_size} allow={len(allow)} ===")
    if rt.wa_we_dir:
        print(f"WA/WE dir: {rt.wa_we_dir}")
    else:
        print(f"WA: {rt.wa}")
        print(f"WE: {rt.we}")
    if not args.dry_run:
        print("Position mouse on first green PDA row, then wait…")
        time.sleep(2.0)

    # C: Create TimingProfile (loads prior samples if file exists)
    timing_profile = TimingProfile(
        path=rt.timing_profile_path,
        config=rt.adaptive_timing_config,
    )
    # C.4: Apply learned waits to timing dict when adaptive timing enabled
    if rt.adaptive_timing_enabled:
        rt.timing = timing_profile.apply_to(rt.timing)

    # B.1: Create ColorProfile from config path for auto-learning
    color_profile = ColorProfile(rt.color_profile_path)

    # B.2: Inject color_fn when color detection enabled for live pixel sampling
    color_fn = None
    if rt.color_detection_enabled:

        def _production_color_fn(x: int, y: int) -> tuple[int, int, int]:
            """Grab pixel at absolute screen coordinates for row classification."""
            from PIL import ImageGrab  # deferred import

            img = ImageGrab.grab(bbox=(x, y, x + 1, y + 1))
            p = img.getpixel((0, 0))
            if isinstance(p, int):
                return (p, p, p)
            return tuple(p[:3])

        color_fn = _production_color_fn

    runner = VoidRunner(
        rt,
        allow,
        calib,
        dry_run=args.dry_run,
        anchor=anchor or ((100, 200) if args.dry_run else None),
        max_rows=args.max_rows,
        auto_reanchor=args.auto_reanchor or args.dry_run,
        title_fn=(lambda: "Softproviding Core - list") if args.dry_run else None,
        rect_fn=(lambda: Rect(0, 0, 960, 1080)) if args.dry_run else None,
        color_profile=color_profile,
        color_fn=color_fn,
        timing_profile=timing_profile,
    )
    runner.wa_data = _wa_excel
    runner.we_data = _we_excel
    try:
        summary = runner.run()
    except CaptureError as exc:
        print(f"STOP capture_required_fail: {exc}")
        return _EXIT_CAPTURE
    print(json.dumps(summary.get("counts", summary), indent=2, ensure_ascii=False))
    print(f"final_state={summary.get('final_state')} reason={summary.get('reason')}")
    return exit_code_for_summary(summary)


if __name__ == "__main__":
    raise SystemExit(main())
