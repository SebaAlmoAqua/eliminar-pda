"""Incremental SAP WebGUI steps with per-operation annulment guards."""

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


def set_center_and_creation_dates(page, workbook_path):
    """Select AI09 and use the current workbook for both creation dates."""
    book = load_workbook_data(workbook_path)
    if not book.date_min or not book.date_max:
        raise ValueError("Workbook must contain valid Fecha de creación dates")
    start = date.fromisoformat(book.date_min).strftime("%d.%m.%Y")
    end = date.fromisoformat(book.date_max).strftime("%d.%m.%Y")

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


def operation_codes_from_workbook(workbook_path):
    """Return distinct PDA operations from one workbook without silent skips."""
    codes = []
    rows = load_workbook_data(workbook_path).rows
    if not rows or "Operación PDA" not in rows[0]:
        raise ValueError("Workbook must contain Operación PDA rows")
    for row in rows:
        code = normalize_op(row["Operación PDA"])
        if code is None:
            raise ValueError("Invalid Operación PDA value in workbook")
        codes.append(code)
    return list(dict.fromkeys(codes))


def upload_pda_operations(page, workbook_path):
    """Load one workbook into the PDA selection and return without running it."""
    codes = operation_codes_from_workbook(workbook_path)
    page.get_by_role(
        "heading", name="Softproviding Core - Cockpit de datos PDA"
    ).wait_for(state="visible")
    operation = page.get_by_role("textbox", name="Operación PDA")
    if operation.input_value():
        raise ValueError("Operación PDA already selected; clear it before another batch")
    operation.locator(
        "xpath=following::*[@role='button' and @title='Selección múltiple'][1]"
    ).click()
    dialog = page.get_by_role("dialog", name="Selección múltiple para Operación PDA")
    if dialog.get_by_role("textbox", name="Valor indiv.").first.input_value():
        raise ValueError("Operación PDA dialog already contains values")
    page.evaluate("(text) => navigator.clipboard.writeText(text)", "\r\n".join(codes))
    dialog.get_by_role(
        "button", name=re.compile(r"^Upload del portapapeles")
    ).click()
    dialog.get_by_role(
        "tab", name=f"Seleccionar valores ind. ({len(codes)})"
    ).wait_for(state="visible")
    dialog.get_by_role("button", name="Tomar (F8)").click()
    dialog.wait_for(state="hidden")
    if operation.input_value() != codes[0]:
        raise ValueError("Operación PDA selection did not return to the cockpit")
    return len(codes)


def execute_pda_report(page, workbook_path):
    """Run the selected workbook report and expand its process tree; never void."""
    book = load_workbook_data(workbook_path)
    codes = operation_codes_from_workbook(workbook_path)
    if not book.date_min or not book.date_max:
        raise ValueError("Workbook must contain valid Fecha de creación dates")
    start = page.get_by_role("textbox", name="Fecha de creación")
    expected_dates = tuple(
        date.fromisoformat(value).strftime("%d.%m.%Y")
        for value in (book.date_min, book.date_max)
    )
    if (
        page.get_by_role("textbox", name="Centro Necesarios").input_value() != "AI09"
        or page.get_by_role("textbox", name="Operación PDA").input_value() != codes[0]
        or (start.input_value(), start.locator("xpath=following::input[1]").input_value())
        != expected_dates
        or page.get_by_role("button", name="Selección múltiple (activa)").count() != 1
    ):
        raise ValueError("SAP filters do not match the current workbook")

    page.get_by_role("button", name="Ejecutar  Resaltado").click()
    page.get_by_role("heading", name=f"{len(codes)}  Operaciones PDA").wait_for(
        state="visible"
    )
    page.get_by_role("gridcell", name="Nivel 1 Comprimidos").get_by_text(
        "Desplegar nodo"
    ).click()
    page.get_by_role("gridcell", name="Nivel 1 Desplegado").wait_for(
        state="visible"
    )
    page.get_by_role("gridcell", name="Nivel 2").first.wait_for(state="visible")
    return len(codes)


def annul_pda_operation(page, allowed_codes, code, doc_type):
    """Annul exactly one verified green PDA detail of doc_type; never retry an uncertain click."""
    if doc_type not in ("WA", "WE"):
        raise ValueError(f"Unsupported document type: {doc_type!r}")
    if code not in allowed_codes or not re.match(
        rf"^Softproviding Core - Operación PDA {re.escape(code)} - ", page.title()
    ):
        raise ValueError("Selected PDA is not the requested operation")
    icon = """code => {const b=[...document.querySelectorAll('[role="button"]')]
        .find(x=>x.textContent?.trim()===code);
        return b?.closest('tr')?.cells[0]?.querySelector('svg use')
        ?.getAttribute('xlink:href')||null} """
    detail = """() => {const rows=[...document.querySelectorAll('tr')],
        value=label=>rows.find(r=>r.cells?.length>1 &&
        r.cells[0].textContent.trim()===label)?.cells[1]?.textContent.trim();
        return [value('Operación PDA :'),value('Tipo de documento :')]}"""
    if (
        page.evaluate(icon, code) != "#_SAPGUI-icons_1_s_b_bokd"
        or page.evaluate(detail) != [code, doc_type]
    ):
        raise ValueError("PDA detail or green status could not be verified")
    button = page.get_by_role("button", name="Anular", exact=True)
    if button.count() != 1 or not button.is_enabled():
        raise ValueError("Anular is not available for the selected PDA")
    button.click()
    page.wait_for_function(
        """code => {const b=[...document.querySelectorAll('[role="button"]')]
            .find(x=>x.textContent?.trim()===code),
            status=b?.closest('tr')?.cells[0]?.querySelector('svg use')
            ?.getAttribute('xlink:href'),
            success=[...document.querySelectorAll('[role="alert"],[role="note"]')]
            .some(x=>x.textContent?.includes('Con éxito')&&x.textContent?.includes(code)),
            anular=[...document.querySelectorAll('[role="button"],button')]
            .some(x=>x.textContent?.trim()==='Anular'||x.title==='Anular');
            return status==='#_SAPGUI-icons_1_s_b_ston'&&success&&!anular}""",
        arg=code,
        timeout=20000,
    )
