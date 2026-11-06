"""Offline checks for the incremental SAP WebGUI path."""

import re

import pytest

from webgui.steps import (
    annul_pda_operation,
    execute_pda_report,
    operation_codes_from_workbook,
    select_pda_cockpit,
    set_center_and_creation_dates,
    upload_pda_operations,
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


def test_set_center_and_creation_dates_uses_only_current_workbook(tmp_path):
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
    workbook("WE.xlsx", [datetime(2026, 10, 1), datetime(2026, 12, 4)])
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

    set_center_and_creation_dates(Page(), wa)

    assert events == [
        ("Softproviding Core - Cockpit de datos PDA", "wait_for", "visible"),
        ("Centro Necesarios", "fill", "AI"),
        ("Centro Necesarios", "press", "F4"),
        ("Dialog Centro", "fill", "AI09"),
        ("Ir", "click"),
        ("AI09 gridcell", "click"),
        ("OK", "click"),
        ("Fecha de creación", "fill", "03.11.2026"),
        ("Fecha de creación end", "fill", "05.11.2026"),
    ]


def test_set_center_and_creation_dates_rejects_missing_input_before_browser(tmp_path):
    with pytest.raises(FileNotFoundError):
        set_center_and_creation_dates(None, tmp_path / "WA.xlsx")


def test_set_center_and_creation_dates_rejects_empty_dates_before_browser(tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "WA.xlsx"
    wb = Workbook()
    wb.active.append(["Fecha de creación", "Operación PDA"])
    wb.active.append([None, 123])
    wb.save(path)

    with pytest.raises(ValueError, match="valid Fecha de creación dates"):
        set_center_and_creation_dates(None, path)


def test_operation_codes_from_workbook_keeps_each_batch_separate(tmp_path):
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

    assert operation_codes_from_workbook(paths[0]) == ["00123", "456"]
    assert operation_codes_from_workbook(paths[1]) == ["456", "0789"]


def test_operation_codes_from_workbook_rejects_missing_or_invalid_rows(tmp_path):
    from openpyxl import Workbook

    wa = tmp_path / "WA.xlsx"
    wb = Workbook()
    wb.active.append(["Operación PDA"])
    wb.active.append(["123"])
    wb.save(wa)
    with pytest.raises(FileNotFoundError):
        operation_codes_from_workbook(tmp_path / "WE.xlsx")

    we = tmp_path / "WE.xlsx"
    wb = Workbook()
    wb.active.append(["Operación PDA"])
    wb.active.append(["not-a-code"])
    wb.save(we)
    with pytest.raises(ValueError, match="Operación PDA"):
        operation_codes_from_workbook(we)


def test_upload_pda_operations_checks_count_before_f8(tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "WA.xlsx"
    wb = Workbook()
    wb.active.append(["Operación PDA"])
    wb.active.append(["00123"])
    wb.active.append(["456"])
    wb.save(path)
    events = []

    class Locator:
        def __init__(self, name):
            self.name = name

        def wait_for(self, *, state):
            events.append((self.name, "wait_for", state))

        def input_value(self):
            return "00123" if self.name == "operation" and ("Tomar", "click") in events else ""

        def locator(self, selector):
            assert selector == "xpath=following::*[@role='button' and @title='Selección múltiple'][1]"
            return Locator("multiple selection")

        def click(self):
            events.append((self.name, "click"))

        def get_by_role(self, role, *, name):
            if self.name == "dialog":
                if role == "tab":
                    assert name == "Seleccionar valores ind. (2)"
                    return Locator("count 2")
                if role == "textbox":
                    assert name == "Valor indiv."
                    return self
                if role == "button":
                    assert name == "Tomar (F8)" or name.search("Upload del portapapeles")
                    return Locator("Tomar" if name == "Tomar (F8)" else "Upload")
            raise AssertionError((self.name, role, name))

        @property
        def first(self):
            return self

    class Page:
        def get_by_role(self, role, *, name):
            return Locator("dialog" if role == "dialog" else "operation" if name == "Operación PDA" else "heading")

        def evaluate(self, script, payload):
            assert script == "(text) => navigator.clipboard.writeText(text)"
            assert payload == "00123\r\n456"
            events.append(("clipboard", "write", 2))

    assert upload_pda_operations(Page(), path) == 2
    assert events == [
        ("heading", "wait_for", "visible"),
        ("multiple selection", "click"),
        ("clipboard", "write", 2),
        ("Upload", "click"),
        ("count 2", "wait_for", "visible"),
        ("Tomar", "click"),
        ("dialog", "wait_for", "hidden"),
    ]


def test_upload_pda_operations_refuses_existing_selection_before_clipboard(tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "WA.xlsx"
    wb = Workbook()
    wb.active.append(["Operación PDA"])
    wb.active.append(["123"])
    wb.save(path)

    class Page:
        def get_by_role(self, role, *, name):
            assert role == "heading" or (role == "textbox" and name == "Operación PDA")
            return self

        def wait_for(self, *, state):
            pass

        def input_value(self):
            return "already selected"

    with pytest.raises(ValueError, match="already selected"):
        upload_pda_operations(Page(), path)


def test_upload_pda_operations_does_not_take_unverified_count(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr("webgui.steps.operation_codes_from_workbook", lambda _: ["123"])
    page, heading, operation, dialog, cell, tab, upload, take = (Mock() for _ in range(8))
    operation.input_value.return_value = ""
    cell.first.input_value.return_value = ""
    tab.wait_for.side_effect = TimeoutError("SAP did not show one value")

    def page_role(role, *, name):
        return {"heading": heading, "textbox": operation, "dialog": dialog}[role]

    def dialog_role(role, *, name):
        if role == "textbox":
            return cell
        if role == "tab":
            assert name == "Seleccionar valores ind. (1)"
            return tab
        return upload if name.search("Upload del portapapeles") else take

    page.get_by_role.side_effect = page_role
    dialog.get_by_role.side_effect = dialog_role
    with pytest.raises(TimeoutError, match="one value"):
        upload_pda_operations(page, "unused")
    take.click.assert_not_called()


def test_execute_pda_report_checks_current_workbook_before_click(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr("webgui.steps.load_workbook_data", lambda _: Mock(date_min="2026-10-26", date_max="2026-10-30"))
    monkeypatch.setattr("webgui.steps.operation_codes_from_workbook", lambda _: ["2875742659"])
    page = Mock()
    center, operation, start, end, execute, summary, collapsed, expanded, leaf, active = (Mock() for _ in range(10))
    center.input_value.return_value = "AI09"
    operation.input_value.return_value = "2875742659"
    start.input_value.return_value = "26.10.2026"
    end.input_value.return_value = "30.10.2026"
    start.locator.return_value = end
    summary.count.return_value = 1
    leaf.count.return_value = 1
    active.count.return_value = 1

    def by_role(role, *, name):
        if role == "textbox":
            return {"Centro Necesarios": center, "Operación PDA": operation, "Fecha de creación": start}[name]
        if role == "button":
            return {"Ejecutar  Resaltado": execute, "Selección múltiple (activa)": active}[name]
        if role == "heading":
            assert name == "1  Operaciones PDA"
            return summary
        if role == "gridcell":
            if name == "Nivel 1 Comprimidos":
                return collapsed
            if name == "Nivel 1 Desplegado":
                return expanded
            assert name == "Nivel 2"
            return leaf
        raise AssertionError((role, name))

    page.get_by_role.side_effect = by_role
    assert execute_pda_report(page, "WE.xlsx") == 1
    execute.click.assert_called_once_with()
    collapsed.get_by_text.assert_called_once_with("Desplegar nodo")
    collapsed.get_by_text.return_value.click.assert_called_once_with()
    expanded.wait_for.assert_called_once_with(state="visible")

    operation.input_value.return_value = "WA code"
    execute.reset_mock()
    with pytest.raises(ValueError, match="workbook"):
        execute_pda_report(page, "WE.xlsx")
    execute.click.assert_not_called()


def test_annul_pda_operation_checks_identity_and_color_before_one_click():
    from unittest.mock import Mock

    code = "2878848204"
    page = Mock()
    button = page.get_by_role.return_value
    button.count.return_value = 1
    button.is_enabled.return_value = True
    page.title.return_value = f"Softproviding Core - Operación PDA {code} - Los campos están bloqu"
    page.evaluate.side_effect = ["#_SAPGUI-icons_1_s_b_bokd", [code, "WE"]]

    annul_pda_operation(page, {code}, code, "WE")
    button.click.assert_called_once_with()
    page.wait_for_function.assert_called_once()


def test_annul_pda_operation_annuls_wa_when_detail_matches():
    from unittest.mock import Mock

    code = "2878848204"
    page = Mock()
    button = page.get_by_role.return_value
    button.count.return_value = 1
    button.is_enabled.return_value = True
    page.title.return_value = f"Softproviding Core - Operación PDA {code} - Los campos están bloqu"
    page.evaluate.side_effect = ["#_SAPGUI-icons_1_s_b_bokd", [code, "WA"]]

    annul_pda_operation(page, {code}, code, "WA")
    button.click.assert_called_once_with()
    page.wait_for_function.assert_called_once()


def test_annul_pda_operation_refuses_unknown_document_type():
    from unittest.mock import Mock

    page = Mock()
    with pytest.raises(ValueError, match="document type"):
        annul_pda_operation(page, {"123"}, "123", "XX")
    page.title.assert_not_called()
    page.evaluate.assert_not_called()
    page.get_by_role.return_value.click.assert_not_called()


@pytest.mark.parametrize("allowed,icon,detail", [
    (set(), "#_SAPGUI-icons_1_s_b_bokd", ["123", "WE"]),
    ({"123"}, "#_SAPGUI-icons_1_s_b_ston", ["123", "WE"]),
    ({"123"}, "#_SAPGUI-icons_1_s_b_bokd", ["other", "WE"]),
    ({"123"}, "#_SAPGUI-icons_1_s_b_bokd", ["123", "WA"]),
])
def test_annul_pda_operation_refuses_unverified_target(allowed, icon, detail):
    from unittest.mock import Mock

    page = Mock()
    page.title.return_value = "Softproviding Core - Operación PDA 123 - Los campos están bloqu"
    page.evaluate.side_effect = [icon, detail]
    with pytest.raises(ValueError):
        annul_pda_operation(page, allowed, "123", "WE")
    page.get_by_role.return_value.click.assert_not_called()


def test_annul_pda_operation_never_retries_unknown_outcome():
    from unittest.mock import Mock

    page = Mock()
    page.title.return_value = "Softproviding Core - Operación PDA 123 - Los campos están bloqu"
    page.evaluate.side_effect = ["#_SAPGUI-icons_1_s_b_bokd", ["123", "WE"]]
    button = page.get_by_role.return_value
    button.count.return_value = 1
    button.is_enabled.return_value = True
    page.wait_for_function.side_effect = TimeoutError("uncertain result")
    with pytest.raises(TimeoutError, match="uncertain result"):
        annul_pda_operation(page, {"123"}, "123", "WE")
    button.click.assert_called_once_with()


@pytest.mark.parametrize("count,enabled", [(0, True), (2, True), (1, False)])
def test_annul_pda_operation_requires_available_button(count, enabled):
    from unittest.mock import Mock

    page = Mock()
    page.title.return_value = "Softproviding Core - Operación PDA 123 - Los campos están bloqu"
    page.evaluate.side_effect = ["#_SAPGUI-icons_1_s_b_bokd", ["123", "WE"]]
    button = page.get_by_role.return_value
    button.count.return_value = count
    button.is_enabled.return_value = enabled
    with pytest.raises(ValueError, match="not available"):
        annul_pda_operation(page, {"123"}, "123", "WE")
    button.click.assert_not_called()
    page.wait_for_function.assert_not_called()
