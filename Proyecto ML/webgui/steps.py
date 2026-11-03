"""Incremental SAP WebGUI steps; no business-changing actions."""

from datetime import date
import re

from bot.controller.allowlist import load_workbook_data, normalize_op


def select_pda_cockpit(page):
    """Select the PDA cockpit from the process cockpit selection screen."""
    page.get_by_role(
        "heading", name="Softproviding Core - Cockpit de datos de proceso"
    ).wait_for(state="visible")
    page.get_by_role("radio", name="Cockpit de datos PDA").check()
    page.get_by_role(
        "heading", name="Softproviding Core - Cockpit de datos PDA"
    ).wait_for(state="visible")


def set_center_and_creation_dates(page, wa_path, we_path):
    """Select AI09 and set the inclusive creation-date range from WA and WE."""
    books = [load_workbook_data(path) for path in (wa_path, we_path)]
    if any(not book.date_min or not book.date_max for book in books):
        raise ValueError("WA and WE must each contain valid Fecha de creación dates")
    first = min(book.date_min for book in books)
    last = max(book.date_max for book in books)
    start = date.fromisoformat(first).strftime("%d.%m.%Y")
    end = date.fromisoformat(last).strftime("%d.%m.%Y")

    page.get_by_role(
        "heading", name="Softproviding Core - Cockpit de datos PDA"
    ).wait_for(state="visible")
    center = page.get_by_role("textbox", name="Centro Necesarios")
    center.fill("AI")
    center.press("F4")
    dialog = page.get_by_role("dialog", name=re.compile(r"^Centro \("))
    dialog.get_by_role("textbox", name="Centro").fill("AI09")
    dialog.get_by_role("button", name=re.compile(r"^Ir\b")).click()
    dialog.get_by_role("gridcell", name="AI09").click()
    dialog.get_by_role("button", name=re.compile(r"^OK\b")).click()
    creation_date = page.get_by_role("textbox", name="Fecha de creación")
    creation_date.fill(start)
    # shortcut: the end date is the next input in this SAP layout; scope it if the layout changes.
    creation_date.locator("xpath=following::input[1]").fill(end)


def operation_codes_from_workbooks(wa_path, we_path):
    """Return every distinct PDA operation from WA then WE, without silent skips."""
    codes = []
    for path in (wa_path, we_path):
        rows = load_workbook_data(path).rows
        if not rows or "Operación PDA" not in rows[0]:
            raise ValueError("Workbook must contain Operación PDA rows")
        for row in rows:
            code = normalize_op(row["Operación PDA"])
            if code is None:
                raise ValueError("Invalid Operación PDA value in workbook")
            codes.append(code)
    return list(dict.fromkeys(codes))
