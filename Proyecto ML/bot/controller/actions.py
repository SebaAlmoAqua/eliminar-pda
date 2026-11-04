# -*- coding: utf-8 -*-
"""Chrome action adapters — allow-set only. No membership / policy."""
from __future__ import annotations

import time
from typing import Callable, Protocol

__all__ = [
    "ALLOWED_ACTIONS",
    "FORBIDDEN_ACTIONS",
    "ActionError",
    "ActionDriver",
    "PyAutoGuiDriver",
    "NullDriver",
    "execute",
    "safe_execute",
    "assert_allowed",
]

ALLOWED_ACTIONS = frozenset(
    {
        "select",
        "dblclick",
        "anular",
        "enter",
        "go_to_list",
        "page_down",
    }
)

FORBIDDEN_ACTIONS = frozenset(
    {
        "finalizar",
        "back",
        "toolbar",
        "back_chevron",
        "write_sap",
        "type_text",
    }
)


class ActionError(ValueError):
    """Raised when a non-allow-listed chrome action is requested."""


class ActionDriver(Protocol):
    def click(self, x: int, y: int) -> None: ...
    def double_click(self, x: int, y: int) -> None: ...
    def move_to(self, x: int, y: int, duration: float = 0.12) -> None: ...
    def press_enter(self) -> None: ...
    def press_page_down(self) -> None: ...
    def position(self) -> tuple[int, int]: ...


class NullDriver:
    """Test double — records calls, no OS I/O."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def click(self, x: int, y: int) -> None:
        self.calls.append(("click", x, y))

    def double_click(self, x: int, y: int) -> None:
        self.calls.append(("double_click", x, y))

    def move_to(self, x: int, y: int, duration: float = 0.12) -> None:
        self.calls.append(("move_to", x, y, duration))

    def press_enter(self) -> None:
        self.calls.append(("press_enter",))

    def press_page_down(self) -> None:
        self.calls.append(("press_page_down",))

    def position(self) -> tuple[int, int]:
        self.calls.append(("position",))
        return (0, 0)


class PyAutoGuiDriver:
    """Live pyautogui adapter. FAILSAFE must stay on."""

    def __init__(self, pause: float = 0.15) -> None:
        import pyautogui

        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = pause
        self._pg = pyautogui

    def click(self, x: int, y: int) -> None:
        self._pg.click(x, y)

    def double_click(self, x: int, y: int) -> None:
        self._pg.doubleClick(x, y)

    def move_to(self, x: int, y: int, duration: float = 0.12) -> None:
        self._pg.moveTo(x, y, duration=duration)

    def press_enter(self) -> None:
        self._pg.press("enter")

    def press_page_down(self) -> None:
        self._pg.press("pgdn")

    def position(self) -> tuple[int, int]:
        p = self._pg.position()
        return int(p.x), int(p.y)


def assert_allowed(action: str) -> str:
    key = action.strip().lower()
    if key in FORBIDDEN_ACTIONS or key.startswith("finalizar"):
        raise ActionError(f"forbidden chrome action: {action}")
    if key not in ALLOWED_ACTIONS:
        raise ActionError(f"action not in allow-set: {action}")
    return key


def execute(
    action: str,
    driver: ActionDriver,
    *,
    x: int | None = None,
    y: int | None = None,
    sleep_s: float = 0.0,
    sleeper: Callable[[float], None] | None = None,
) -> None:
    """Run one chrome action. Rejects Finalizar/back/toolbar/unknown."""
    key = assert_allowed(action)
    sleep = sleeper or time.sleep

    if key == "select":
        if x is None or y is None:
            raise ActionError("select requires x,y")
        driver.move_to(x, y)
        if sleep_s:
            sleep(min(sleep_s, 0.15))
        driver.click(x, y)
    elif key == "dblclick":
        if x is None or y is None:
            raise ActionError("dblclick requires x,y")
        driver.move_to(x, y)
        driver.double_click(x, y)
    elif key == "anular":
        if x is None or y is None:
            raise ActionError("anular requires x,y (from frac_xy * rect)")
        driver.move_to(x, y, duration=0.2)
        sleep(0.15)
        # Click twice — first to focus/activate, second to trigger
        driver.click(x, y)
        sleep(0.05)
        driver.click(x, y)
    elif key == "enter":
        driver.press_enter()
    elif key == "go_to_list":
        if x is None or y is None:
            raise ActionError("go_to_list requires x,y (from list frac)")
        driver.click(x, y)
    elif key == "page_down":
        driver.press_page_down()
    else:
        raise ActionError(f"unhandled action: {key}")

    if sleep_s > 0:
        sleep(sleep_s)


def safe_execute(
    action: str,
    driver: ActionDriver,
    *,
    allowed_actions: tuple[str, ...] | list[str] | frozenset[str],
    can_anular_flag: bool = False,
    x: int | None = None,
    y: int | None = None,
    sleep_s: float = 0.0,
    sleeper: Callable[[float], None] | None = None,
) -> None:
    """FSM-gated execute: action must be in allowed_actions; anular needs flag."""
    key = assert_allowed(action)
    allowed = {a.strip().lower() for a in allowed_actions}
    if key not in allowed:
        raise ActionError(f"action not permitted by FSM allowed_actions: {key}")
    if key == "anular" and not can_anular_flag:
        raise ActionError("anular requires can_anular")
    execute(key, driver, x=x, y=y, sleep_s=sleep_s, sleeper=sleeper)
