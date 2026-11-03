"""Offline checks for the incremental SAP WebGUI path."""

import re

import pytest

from webgui.steps import (
    operation_codes_from_workbooks,
    select_pda_cockpit,
    set_center_and_creation_dates,
)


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

        def press(self, key):
            events.append((self.name, "press", key))

        def wait_for(self, *, state):
            events.append((self.name, "wait_for", state))

        def click(self):
            events.append((self.name, "click"))

        def locator(self, selector):
            assert selector == "xpath=following::input[1]"
            return Locator("Fecha de creación end")

        def get_by_role(self, role, *, name=None):
            assert self.name == "Centro dialog"
            if role == "textbox":
                assert name == "Centro"
                return Locator("Dialog Centro")
            if role == "gridcell":
                assert name == "AI09"
                return Locator("AI09 gridcell")
            assert role == "button" and isinstance(name, re.Pattern)
            assert name.search("Ir  Resaltado") or name.search("OK  Resaltado")
            return Locator("Ir" if name.search("Ir  Resaltado") else "OK")

    class Page:
        def get_by_role(self, role, *, name=None):
            if role == "dialog":
                assert isinstance(name, re.Pattern) and name.search("Centro (1)")
                return Locator("Centro dialog")
            return Locator(name or role)

    set_center_and_creation_dates(Page(), wa, we)

    assert events == [
        ("Softproviding Core - Cockpit de datos PDA", "wait_for", "visible"),
        ("Centro Necesarios", "fill", "AI"),
        ("Centro Necesarios", "press", "F4"),
        ("Dialog Centro", "fill", "AI09"),
        ("Ir", "click"),
        ("AI09 gridcell", "click"),
        ("OK", "click"),
        ("Fecha de creación", "fill", "01.11.2026"),
        ("Fecha de creación end", "fill", "05.11.2026"),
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


def test_operation_codes_from_workbooks_preserves_order_and_leading_zeroes(tmp_path):
    from openpyxl import Workbook

    paths = []
    for name, codes in (("WA.xlsx", ["00123", "456"]), ("WE.xlsx", ["456", "0789"])):
        path = tmp_path / name
        wb = Workbook()
        wb.active.append(["Operación PDA"])
        for code in codes:
            wb.active.append([code])
        wb.save(path)
        paths.append(path)

    assert operation_codes_from_workbooks(*paths) == ["00123", "456", "0789"]


def test_operation_codes_from_workbooks_rejects_missing_or_invalid_rows(tmp_path):
    from openpyxl import Workbook

    wa = tmp_path / "WA.xlsx"
    wb = Workbook()
    wb.active.append(["Operación PDA"])
    wb.active.append(["123"])
    wb.save(wa)
    with pytest.raises(FileNotFoundError):
        operation_codes_from_workbooks(wa, tmp_path / "WE.xlsx")

    we = tmp_path / "WE.xlsx"
    wb = Workbook()
    wb.active.append(["Operación PDA"])
    wb.active.append(["not-a-code"])
    wb.save(we)
    with pytest.raises(ValueError, match="Operación PDA"):
        operation_codes_from_workbooks(wa, we)
