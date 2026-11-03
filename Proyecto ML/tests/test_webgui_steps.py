"""Offline checks for the incremental SAP WebGUI path."""

import pytest

from webgui.steps import select_pda_cockpit


def test_select_pda_cockpit_checks_screen_before_and_after():
    events = []

    class Locator:
        def __init__(self, name):
            self.name = name

        def wait_for(self, *, state):
            events.append((self.name, "wait_for", state))

        def check(self):
            events.append((self.name, "check"))

    class Page:
        def get_by_role(self, role, *, name):
            assert role in {"heading", "radio"}
            return Locator(name)

    select_pda_cockpit(Page())

    assert events == [
        ("Softproviding Core - Cockpit de datos de proceso", "wait_for", "visible"),
        ("Cockpit de datos PDA", "check"),
        ("Softproviding Core - Cockpit de datos PDA", "wait_for", "visible"),
    ]


def test_select_pda_cockpit_does_not_click_from_wrong_screen():
    class Page:
        def get_by_role(self, role, *, name):
            if role == "radio":
                pytest.fail("radio requested before the screen was verified")
            return self

        def wait_for(self, *, state):
            raise TimeoutError("wrong screen")

    with pytest.raises(TimeoutError, match="wrong screen"):
        select_pda_cockpit(Page())
