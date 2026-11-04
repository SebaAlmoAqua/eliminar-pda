# -*- coding: utf-8 -*-
"""P0-4: safe_execute only permits FSM allowed_actions; anular needs can_anular."""
from __future__ import annotations

import pytest

from bot.controller.actions import ActionError, NullDriver, safe_execute
from bot.controller.fsm import (
    Event,
    FsmConfig,
    State,
    can_anular,
    initial_context,
    transition,
)


def test_safe_execute_rejects_action_not_in_allowed():
    driver = NullDriver()
    with pytest.raises(ActionError, match="not permitted|allowed"):
        safe_execute(
            "anular",
            driver,
            allowed_actions=("select", "dblclick"),
            can_anular_flag=False,
            x=1,
            y=2,
        )
    assert driver.calls == []


def test_safe_execute_allows_select_when_listed():
    driver = NullDriver()
    safe_execute(
        "select",
        driver,
        allowed_actions=("select", "dblclick"),
        can_anular_flag=False,
        x=10,
        y=20,
    )
    assert any(c[0] == "click" for c in driver.calls)


def test_safe_execute_anular_requires_can_anular():
    driver = NullDriver()
    with pytest.raises(ActionError, match="anular|can_anular"):
        safe_execute(
            "anular",
            driver,
            allowed_actions=("anular",),
            can_anular_flag=False,
            x=1,
            y=2,
        )
    driver2 = NullDriver()
    safe_execute(
        "anular",
        driver2,
        allowed_actions=("anular",),
        can_anular_flag=True,
        x=5,
        y=6,
    )
    assert any(c[0] == "click" for c in driver2.calls)


def test_can_anular_aligns_with_fsm_arm():
    cfg = FsmConfig()
    ctx = initial_context(cfg)
    for ev, kw in [
        (Event.START, {}),
        (Event.TITLE_OK, {"title": "Softproviding Core"}),
        (Event.ROW_READY, {}),
        (Event.DETAIL_OK, {"op": "1"}),
        (Event.COLOR_OK, {}),
    ]:
        ctx = transition(ctx, ev, cfg=cfg, **kw).context
        assert not can_anular(ctx)
    res = transition(ctx, Event.ALLOWLIST_OK, cfg=cfg, op="1", allowlisted=True)
    assert res.context.state == State.CLICK_ANULAR
    assert can_anular(res.context)
    assert "anular" in res.allowed_actions
