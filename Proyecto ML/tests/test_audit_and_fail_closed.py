# -*- coding: utf-8 -*-
"""Audit reconstruct + fail-closed wiring via VoidRunner dry paths."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from bot.controller.actions import NullDriver
from bot.controller.allowlist import Allowlist
from bot.controller.fsm import State
from bot.logging_audit import AuditLog, reconstruct_summary
from bot.run_void import RuntimeConfig, VoidRunner, load_runtime_config
from bot.sap_window import Rect


def test_audit_reconstruct_voided_skipped_stopped(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    log.emit("voided", op="1", status="ok")
    log.emit("skip", op="2", status="skip", reason="no_detail")
    log.emit("stop", op="3", status="stop", reason="off_allowlist")
    summary = reconstruct_summary(log.events)
    assert summary["counts"]["voided"] == 1
    assert summary["counts"]["skipped"] == 1
    assert summary["counts"]["stopped"] == 1
    assert summary["stopped"][0]["reason"] == "off_allowlist"
    # no secrets
    log.emit("x", password="secret")  # should scrub on write
    raw = (tmp_path / "a.jsonl").read_text(encoding="utf-8")
    assert "secret" not in raw
    assert "password" not in raw


def test_load_runtime_config_from_repo(repo_root):
    rt = load_runtime_config(repo_root=repo_root)
    assert rt.batch_size >= 1
    assert rt.config_id
    assert "WA" in str(rt.wa) or rt.wa.name.endswith(".xlsx")


def _mini_rt(tmp_path: Path, repo_root: Path, **ctrl_over) -> RuntimeConfig:
    cfg = {
        "config_id": "test-cfg",
        "controller": {
            "batch_size": 5,
            "row_h": 32,
            "retries": 0,
            "confidence_floor": 0.0,
            "capture_enabled": True,
            "capture_required": True,
            **ctrl_over,
        },
        "paths": {
            "wa": "x",
            "we": "y",
            "calibration": str(tmp_path / "cal.json"),
            "captures": str(tmp_path / "captures"),
            "logs": str(tmp_path / "logs"),
        },
        "sap": {
            "title_must_contain": "Softproviding Core",
            "detail_title_substr": "Operación PDA",
            "go_to_list_frac": {"fx": 0.12, "fy": 0.50},
            "popup_keywords": ["warning", "aviso", "mensaje"],
        },
        "color_stub": {"mode": "pass_through"},
        "timing": {},
    }
    cal = {
        "calib_id": "tcal",
        "frac_xy": {"fx": 0.5, "fy": 0.5},
        "go_to_list_frac": {"fx": 0.12, "fy": 0.50},
    }
    (tmp_path / "cal.json").write_text(json.dumps(cal), encoding="utf-8")
    from bot.run_void import RuntimeConfig as RC

    return RC(
        raw=cfg,
        repo_root=repo_root,
        ml_root=repo_root / "Proyecto ML",
        config_id="test-cfg",
        batch_size=int(cfg["controller"]["batch_size"]),
        row_h=32,
        retries=int(cfg["controller"]["retries"]),
        confidence_floor=0.0,
        capture_enabled=True,
        capture_required=bool(cfg["controller"]["capture_required"]),
        wa=tmp_path / "WA.xlsx",
        we=tmp_path / "WE.xlsx",
        calibration=tmp_path / "cal.json",
        captures=tmp_path / "captures",
        logs=tmp_path / "logs",
        title_must_contain="Softproviding Core",
        detail_title_substr="Operación PDA",
        go_to_list_frac=(0.12, 0.50),
        color_mode="pass_through",
        timing={},
        popup_keywords=("warning", "aviso", "mensaje"),
        row_index_mode=str(
            cfg["controller"].get("row_index_mode") or "anchor_is_row0"
        ),
    )


def test_fail_closed_bad_title(tmp_path, repo_root):
    rt = _mini_rt(tmp_path, repo_root)
    runner = VoidRunner(
        rt,
        Allowlist(["111"]),
        json.loads(rt.calibration.read_text(encoding="utf-8")),
        driver=NullDriver(),
        title_fn=lambda: "Notepad",
        rect_fn=lambda: Rect(0, 0, 100, 100),
        anchor=(10, 20),
        dry_run=True,
        max_rows=1,
    )
    summary = runner.run()
    assert summary["final_state"] == State.STOP.value
    assert summary["reason"] == "title_mismatch"
    assert summary["counts"]["stopped"] >= 1


def test_fail_closed_off_list(tmp_path, repo_root):
    rt = _mini_rt(tmp_path, repo_root)
    titles = iter(
        [
            "Softproviding Core - list",
            "Softproviding Core - Operación PDA 999",
        ]
    )

    def title_fn():
        try:
            return next(titles)
        except StopIteration:
            return "Softproviding Core - Operación PDA 999"

    runner = VoidRunner(
        rt,
        Allowlist(["111"]),  # 999 off-list
        json.loads(rt.calibration.read_text(encoding="utf-8")),
        driver=NullDriver(),
        title_fn=title_fn,
        rect_fn=lambda: Rect(0, 0, 1000, 1000),
        anchor=(10, 20),
        dry_run=True,
        max_rows=1,
        auto_reanchor=True,
    )
    summary = runner.run()
    assert summary["final_state"] == State.STOP.value
    assert summary["reason"] == "off_allowlist"


def test_fail_closed_capture_required(tmp_path, repo_root, monkeypatch):
    rt = _mini_rt(tmp_path, repo_root)
    titles = iter(
        [
            "Softproviding Core - list",
            "Softproviding Core - Operación PDA 111",
        ]
    )

    def title_fn():
        try:
            return next(titles)
        except StopIteration:
            return "Softproviding Core - Operación PDA 111"

    runner = VoidRunner(
        rt,
        Allowlist(["111"]),
        json.loads(rt.calibration.read_text(encoding="utf-8")),
        driver=NullDriver(),
        title_fn=title_fn,
        rect_fn=lambda: Rect(0, 0, 1000, 1000),
        anchor=(10, 20),
        dry_run=True,
        max_rows=1,
        auto_reanchor=True,
    )

    real_capture = runner.factory.capture

    def boom(state, **kw):
        from bot.capture.factory import CaptureError

        if state == "CLICK_ANULAR":
            raise CaptureError("forced")
        return real_capture(state, **kw)

    monkeypatch.setattr(runner.factory, "capture", boom)
    summary = runner.run()
    assert summary["final_state"] == State.STOP.value
    assert summary["reason"] == "capture_required_fail"


def test_allowlisted_void_dry(tmp_path, repo_root):
    rt = _mini_rt(tmp_path, repo_root)
    n = {"i": 0}

    def title_fn():
        n["i"] += 1
        if n["i"] == 1:
            return "Softproviding Core - list"
        return "Softproviding Core - Operación PDA 111"

    runner = VoidRunner(
        rt,
        Allowlist(["111"]),
        json.loads(rt.calibration.read_text(encoding="utf-8")),
        driver=NullDriver(),
        title_fn=title_fn,
        rect_fn=lambda: Rect(0, 0, 1000, 1000),
        anchor=(10, 20),
        dry_run=True,
        max_rows=1,
        auto_reanchor=True,
    )
    summary = runner.run()
    assert summary["counts"]["voided"] >= 1
    # captures written
    caps = list((tmp_path / "captures").rglob("*.json"))
    assert caps
