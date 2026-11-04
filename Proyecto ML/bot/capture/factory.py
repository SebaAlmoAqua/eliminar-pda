# -*- coding: utf-8 -*-
"""Per-step PNG + sibling JSON capture factory. Never authorizes voids."""
from __future__ import annotations

import hashlib
import json
import re
import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "CaptureError",
    "CaptureMeta",
    "CaptureFactory",
    "META_REQUIRED_KEYS",
    "is_seed_path",
    "MIN_PNG_BYTES",
    "MIN_PNG_WIDTH",
    "MIN_PNG_HEIGHT",
    "png_dimensions",
    "assert_png_min_size",
    "default_region_screenshot_fn",
]

META_REQUIRED_KEYS = frozenset(
    {
        "op",
        "fsm_state",
        "ts_iso",
        "confidence",
        "image_sha256",
        "calib_id",
        "config_id",
        "status",
        "reason",
        "window_title",
    }
)

# Secrets / credential-like keys must never appear in metadata
_FORBIDDEN_META_KEYS = frozenset(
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

# Reject 1x1 / absurd placeholders when capture is required evidence
# (1x1 PNG is ~68 bytes; min bytes is a soft floor — dimensions are primary)
MIN_PNG_BYTES = 64
MIN_PNG_WIDTH = 16
MIN_PNG_HEIGHT = 16


class CaptureError(RuntimeError):
    """Raised when a required capture cannot be written."""


@dataclass
class CaptureMeta:
    op: str | None
    fsm_state: str
    ts_iso: str
    confidence: float
    image_sha256: str
    calib_id: str
    config_id: str
    status: str  # ok | skip | stop
    reason: str | None
    window_title: str | None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "op": self.op,
            "fsm_state": self.fsm_state,
            "ts_iso": self.ts_iso,
            "confidence": self.confidence,
            "image_sha256": self.image_sha256,
            "calib_id": self.calib_id,
            "config_id": self.config_id,
            "status": self.status,
            "reason": self.reason,
            "window_title": self.window_title,
        }
        for k, v in self.extra.items():
            if k.lower() in _FORBIDDEN_META_KEYS:
                continue
            if k not in d:
                d[k] = v
        return d


_SEED_MARKERS = (
    "Automatizar-sap",
    "_eda_profile",
    "/iter/",
    "\\iter\\",
)


def is_seed_path(path: str | Path) -> bool:
    s = str(path).replace("\\", "/")
    return any(m.replace("\\", "/") in s for m in _SEED_MARKERS if m)


def png_dimensions(data: bytes) -> tuple[int, int] | None:
    """Parse IHDR width/height from PNG bytes; None if not a PNG."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    if data[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return int(w), int(h)


def assert_png_min_size(
    data: bytes,
    *,
    min_bytes: int = MIN_PNG_BYTES,
    min_w: int = MIN_PNG_WIDTH,
    min_h: int = MIN_PNG_HEIGHT,
) -> None:
    """Raise CaptureError if PNG is missing or absurdly small."""
    if len(data) < min_bytes:
        raise CaptureError(
            f"capture PNG too small: {len(data)} bytes (min {min_bytes})"
        )
    dims = png_dimensions(data)
    if dims is None:
        raise CaptureError("capture is not a valid PNG")
    w, h = dims
    if w < min_w or h < min_h:
        raise CaptureError(
            f"capture PNG dimensions too small: {w}x{h} (min {min_w}x{min_h})"
        )


def default_region_screenshot_fn(
    bbox: tuple[int, int, int, int] | None = None,
) -> Callable[[Path], None]:
    """Live screenshot writer (Pillow ImageGrab). Tests inject their own fn."""

    def _write(path: Path) -> None:
        try:
            from PIL import ImageGrab
        except ImportError as exc:  # pragma: no cover
            raise CaptureError("Pillow required for live screenshots") from exc
        img = ImageGrab.grab(bbox=bbox) if bbox else ImageGrab.grab()
        path.parent.mkdir(parents=True, exist_ok=True)
        img.save(path, format="PNG")

    return _write


class CaptureFactory:
    """Writes captures/{run_id}/{seq}_{state}[_crop].png + sibling .json."""

    def __init__(
        self,
        root: str | Path,
        run_id: str | None = None,
        *,
        calib_id: str = "",
        config_id: str = "",
        enabled: bool = True,
        required: bool = True,
        screenshot_fn: Callable[[Path], None] | None = None,
        seed_roots: list[str | Path] | None = None,
        min_png_bytes: int = MIN_PNG_BYTES,
        min_png_width: int = MIN_PNG_WIDTH,
        min_png_height: int = MIN_PNG_HEIGHT,
    ) -> None:
        self.root = Path(root)
        self.run_id = run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = self.root / self.run_id
        self.calib_id = calib_id
        self.config_id = config_id
        self.enabled = enabled
        self.required = required
        self._seq = 0
        self._screenshot_fn = screenshot_fn
        self._seed_roots = [Path(p).resolve() for p in (seed_roots or [])]
        self.min_png_bytes = min_png_bytes
        self.min_png_width = min_png_width
        self.min_png_height = min_png_height

    def _assert_not_seed_write(self, path: Path) -> None:
        resolved = path.resolve()
        for seed in self._seed_roots:
            try:
                resolved.relative_to(seed)
                raise CaptureError(f"refusing write into seed path: {path}")
            except ValueError:
                continue
        if is_seed_path(resolved) and "Proyecto ML" not in str(resolved).replace(
            "\\", "/"
        ):
            # only block classic Automatizar-sap seed trees
            if "Automatizar-sap" in str(resolved):
                raise CaptureError(f"refusing write into seed path: {path}")

    def next_paths(self, state: str, *, crop: bool = False) -> tuple[Path, Path]:
        self._seq += 1
        safe_state = re.sub(r"[^\w\-]+", "_", state)[:64]
        suffix = "_crop" if crop else ""
        name = f"{self._seq:04d}_{safe_state}{suffix}"
        png = self.run_dir / f"{name}.png"
        meta = self.run_dir / f"{name}.json"
        return png, meta

    def capture(
        self,
        state: str,
        *,
        op: str | None = None,
        confidence: float = 1.0,
        status: str = "ok",
        reason: str | None = None,
        window_title: str | None = None,
        crop: bool = False,
        image_bytes: bytes | None = None,
        extra: dict[str, Any] | None = None,
    ) -> CaptureMeta | None:
        """Write PNG+JSON. If disabled, returns None. If required and fails → CaptureError."""
        if not self.enabled:
            return None

        try:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            png_path, json_path = self.next_paths(state, crop=crop)
            self._assert_not_seed_write(png_path)
            self._assert_not_seed_write(json_path)

            if image_bytes is not None:
                png_path.write_bytes(image_bytes)
            elif self._screenshot_fn is not None:
                self._screenshot_fn(png_path)
            else:
                raise CaptureError(
                    "no screenshot_fn or image_bytes; refusing placeholder capture"
                )

            raw = png_path.read_bytes()
            assert_png_min_size(
                raw,
                min_bytes=self.min_png_bytes,
                min_w=self.min_png_width,
                min_h=self.min_png_height,
            )
            sha = hashlib.sha256(raw).hexdigest()
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            meta = CaptureMeta(
                op=op,
                fsm_state=state,
                ts_iso=ts,
                confidence=float(confidence),
                image_sha256=sha,
                calib_id=self.calib_id,
                config_id=self.config_id,
                status=status,
                reason=reason,
                window_title=window_title,
                extra=dict(extra or {}),
            )
            payload = meta.to_dict()
            for k in META_REQUIRED_KEYS:
                if k not in payload:
                    raise CaptureError(f"missing meta key: {k}")
            for fk in _FORBIDDEN_META_KEYS:
                if fk in {x.lower() for x in payload}:
                    raise CaptureError(f"secret-like key forbidden: {fk}")

            json_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return meta
        except CaptureError:
            if self.required:
                raise
            return None
        except Exception as exc:
            if self.required:
                raise CaptureError(str(exc)) from exc
            return None
