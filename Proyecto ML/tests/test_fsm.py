# -*- coding: utf-8 -*-
"""RED/GREEN: pure FSM happy path + fail-closed gates (no Anular)."""
from __future__ import annotations

from bot.controller.fsm import (
    Event,
    FsmConfig,
    State,
    can_anular,
    initial_context,
    transition,
)


def _run(events, cfg=None, **kw):
    cfg = cfg or FsmConfig(batch_size=3)
    ctx = initial_context(cfg)
    results = []
    for ev in events:
        res = transition(ctx, ev, cfg=cfg, **kw.get(ev.name, {}))
        ctx = res.context
        results.append(res)
    return ctx, results


def test_happy_path_reaches_siguiente_with_anular_gated():
    cfg = FsmConfig(batch_size=5)
    ctx = initial_context(cfg)
    seq = [
        (Event.START, {}),
        (Event.TITLE_OK, {}),
        (Event.ROW_READY, {}),
        (Event.DETAIL_OK, {"op": "111"}),
        (Event.COLOR_OK, {}),
        (Event.ALLOWLIST_OK, {"allowlisted": True, "op": "111"}),
    ]
    armed = None
    for ev, kw in seq:
        res = transition(ctx, ev, cfg=cfg, **kw)
        ctx = res.context
        if ctx.state == State.CLICK_ANULAR:
            armed = can_anular(ctx)
            assert "anular" in res.allowed_actions
    assert ctx.state == State.CLICK_ANULAR
    assert armed is True

    res = transition(ctx, Event.ANULAR_DONE, cfg=cfg)
    ctx = res.context
    assert ctx.state == State.CONFIRMAR
    assert not can_anular(ctx)

    res = transition(ctx, Event.CONFIRM_DONE, cfg=cfg)
    ctx = res.context
    res = transition(ctx, Event.LOG_DONE, cfg=cfg)
    ctx = res.context
    res = transition(ctx, Event.NEXT_ROW, cfg=cfg)
    ctx = res.context
    assert ctx.state == State.BUSCAR_FILA


def test_off_list_stops_without_anular():
    cfg = FsmConfig()
    ctx = initial_context(cfg)
    for ev, kw in [
        (Event.START, {}),
        (Event.TITLE_OK, {}),
        (Event.DETAIL_OK, {"op": "999"}),
        (Event.COLOR_OK, {}),
    ]:
        ctx = transition(ctx, ev, cfg=cfg, **kw).context

    res = transition(ctx, Event.ALLOWLIST_FAIL, cfg=cfg, allowlisted=False, op="999")
    ctx = res.context
    assert ctx.state == State.STOP
    assert ctx.reason == "off_allowlist"
    assert "anular" not in res.allowed_actions
    assert can_anular(ctx) is False


def test_title_mismatch_stops_no_anular():
    cfg = FsmConfig()
    ctx = initial_context(cfg)
    ctx = transition(ctx, Event.START, cfg=cfg).context
    res = transition(ctx, Event.TITLE_BAD, cfg=cfg, title="Notepad")
    ctx = res.context
    assert ctx.state == State.STOP
    assert ctx.reason == "title_mismatch"
    assert can_anular(ctx) is False


def test_confidence_below_floor_stops():
    cfg = FsmConfig(confidence_floor=0.5)
    ctx = initial_context(cfg)
    ctx = transition(ctx, Event.START, cfg=cfg).context
    ctx = transition(ctx, Event.TITLE_OK, cfg=cfg).context
    res = transition(ctx, Event.CONFIDENCE_LOW, cfg=cfg, confidence=0.1)
    assert res.context.state == State.STOP
    assert res.context.reason == "confidence_below_floor"
    assert can_anular(res.context) is False


def test_batch_size_triggers_reanchor_pause():
    cfg = FsmConfig(batch_size=2)
    ctx = initial_context(cfg)
    # complete two void cycles → pause
    for i in range(2):
        for ev, kw in [
            (Event.START if i == 0 and ctx.state == State.INICIO else None, {}),
        ]:
            pass
        if ctx.state == State.INICIO:
            ctx = transition(ctx, Event.START, cfg=cfg).context
            ctx = transition(ctx, Event.TITLE_OK, cfg=cfg).context
        if ctx.state == State.RE_ANCHOR_PAUSE:
            break
        # jump to SIGUIENTE-like completion
        ctx = transition(ctx, Event.DETAIL_OK, cfg=cfg, op=str(i)).context
        if ctx.state == State.VERIFICAR_COLOR:
            ctx = transition(ctx, Event.COLOR_OK, cfg=cfg).context
        ctx = transition(
            ctx, Event.ALLOWLIST_OK, cfg=cfg, allowlisted=True, op=str(i)
        ).context
        ctx = transition(ctx, Event.ANULAR_DONE, cfg=cfg).context
        ctx = transition(ctx, Event.CONFIRM_DONE, cfg=cfg).context
        ctx = transition(ctx, Event.LOG_DONE, cfg=cfg).context
        res = transition(ctx, Event.NEXT_ROW, cfg=cfg)
        ctx = res.context
        if res.pause_reanchor or ctx.state == State.RE_ANCHOR_PAUSE:
            break
    assert ctx.state == State.RE_ANCHOR_PAUSE


def test_capture_fail_stops_before_anular():
    cfg = FsmConfig(capture_required=True)
    ctx = initial_context(cfg)
    ctx = transition(ctx, Event.START, cfg=cfg).context
    ctx = transition(ctx, Event.TITLE_OK, cfg=cfg).context
    ctx = transition(ctx, Event.DETAIL_OK, cfg=cfg, op="1").context
    ctx = transition(ctx, Event.COLOR_OK, cfg=cfg).context
    ctx = transition(
        ctx, Event.ALLOWLIST_OK, cfg=cfg, allowlisted=True, op="1"
    ).context
    assert can_anular(ctx)
    res = transition(ctx, Event.CAPTURE_FAIL, cfg=cfg)
    assert res.context.state == State.STOP
    assert res.context.reason == "capture_required_fail"
    assert can_anular(res.context) is False
