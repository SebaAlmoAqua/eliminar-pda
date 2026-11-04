# -*- coding: utf-8 -*-
"""RED/GREEN: chrome allow-set only; reject Finalizar/back/toolbar."""
from __future__ import annotations

import pytest

from bot.controller.actions import (
    ALLOWED_ACTIONS,
    ActionError,
    NullDriver,
    assert_allowed,
    execute,
)


def test_allow_set_membership():
    assert ALLOWED_ACTIONS == frozenset(
        {"select", "dblclick", "anular", "enter", "go_to_list", "page_down"}
    )


@pytest.mark.parametrize("action", sorted(ALLOWED_ACTIONS))
def test_allowed_actions_execute(action):
    d = NullDriver()
    kwargs = {}
    if action != "enter":
        kwargs = {"x": 10, "y": 20}
    execute(action, d, **kwargs, sleep_s=0, sleeper=lambda _s: None)
    assert d.calls  # recorded


@pytest.mark.parametrize(
    "bad",
    ["finalizar", "Finalizar", "back", "toolbar", "back_chevron", "type_text", "unknown"],
)
def test_reject_forbidden_and_unknown(bad):
    d = NullDriver()
    with pytest.raises(ActionError):
        assert_allowed(bad)
    with pytest.raises(ActionError):
        execute(bad, d, x=1, y=2, sleeper=lambda _s: None)
    assert d.calls == []


def test_select_requires_coords():
    d = NullDriver()
    with pytest.raises(ActionError):
        execute("select", d, sleeper=lambda _s: None)
