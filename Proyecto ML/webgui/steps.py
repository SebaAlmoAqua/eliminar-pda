"""Incremental SAP WebGUI steps; no business-changing actions."""

from datetime import date

from bot.controller.allowlist import load_workbook_data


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
    page.get_by_role("textbox", name="Centro Necesarios").fill("AI")
    page.get_by_text("Resultados del proceso de búsqueda").wait_for(state="visible")
    page.get_by_text("AI09", exact=True).last.click()
    dates = page.get_by_text("Fecha de creación:", exact=True).locator(
        "xpath=ancestor::tr[1]"
    ).get_by_role("textbox")
    dates.nth(0).fill(start)
    dates.nth(1).fill(end)
