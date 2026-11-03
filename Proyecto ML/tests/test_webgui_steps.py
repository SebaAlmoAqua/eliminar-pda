"""Offline checks for the incremental SAP WebGUI path."""

import pytest

from webgui.steps import select_pda_cockpit, set_center_and_creation_dates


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


def test_set_center_and_creation_dates_uses_both_workbooks(tmp_path):
    from datetime import datetime
    from openpyxl import Workbook

    def workbook(name, dates):
        path = tmp_path / name
        wb = Workbook()
        ws = wb.active
        ws.append(["Fecha de creación", "Operación PDA"])
        for date in dates:
            ws.append([date, 123])
        wb.save(path)
        return path

    wa = workbook("WA.xlsx", [datetime(2026, 11, 3), datetime(2026, 11, 5)])
    we = workbook("WE.xlsx", [datetime(2026, 11, 1), datetime(2026, 11, 4)])
    events = []

    class Locator:
        def __init__(self, name):
            self.name = name

        def fill(self, value):
            events.append((self.name, "fill", value))

        def wait_for(self, *, state):
            events.append((self.name, "wait_for", state))

        @property
        def last(self):
            return self

        def click(self):
            events.append((self.name, "click"))

        def locator(self, selector):
            assert selector == "xpath=ancestor::tr[1]"
            return self

        def get_by_role(self, role, *, name=None):
            assert role == "textbox"
            return self

        def nth(self, index):
            return Locator(f"{self.name}:{index}")

    class Page:
        def get_by_role(self, role, *, name):
            return Locator(name)

        def get_by_text(self, text, *, exact=False):
            return Locator(text)

    set_center_and_creation_dates(Page(), wa, we)

    assert events == [
        ("Softproviding Core - Cockpit de datos PDA", "wait_for", "visible"),
        ("Centro Necesarios", "fill", "AI"),
        ("Resultados del proceso de búsqueda", "wait_for", "visible"),
        ("AI09", "click"),
        ("Fecha de creación::0", "fill", "01.11.2026"),
        ("Fecha de creación::1", "fill", "05.11.2026"),
    ]


def test_set_center_and_creation_dates_rejects_missing_input_before_browser(tmp_path):
    with pytest.raises(FileNotFoundError):
        set_center_and_creation_dates(None, tmp_path / "WA.xlsx", tmp_path / "WE.xlsx")


def test_set_center_and_creation_dates_rejects_empty_dates_before_browser(tmp_path):
    from openpyxl import Workbook

    paths = []
    for name in ("WA.xlsx", "WE.xlsx"):
        path = tmp_path / name
        wb = Workbook()
        wb.active.append(["Fecha de creación", "Operación PDA"])
        wb.active.append([None, 123])
        wb.save(path)
        paths.append(path)

    with pytest.raises(ValueError, match="valid Fecha de creación dates"):
        set_center_and_creation_dates(None, *paths)
