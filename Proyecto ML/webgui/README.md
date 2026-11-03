# SAP WebGUI workflow

This is a separate, incremental browser path. The existing `bot/` automation remains unchanged. Add only steps the user has supplied and verified; never infer a later SAP action from a screenshot of an earlier screen.

## Step 1 — Select the PDA cockpit

- Starting screen: `Softproviding Core - Cockpit de datos de proceso`.
- Select the radio `Cockpit de datos PDA` under `Área`.
- Expected screen: `Softproviding Core - Cockpit de datos PDA`.
- Implementation: `webgui.steps.select_pda_cockpit(page)` accepts an already authenticated Playwright page; it does not log in, run the report, load a PDA, or click `Anular`.

Use agent-browser CLI/MCP for read-only control discovery; use Playwright for deterministic code and offline tests. Do not store SAP credentials, cookies, or captured production data in this folder.

## Step 2 — Center and creation dates

- On the PDA cockpit screen, type `AI` in `Centro`, open its value-help dialog with F4, filter for `AI09`, and confirm the matching center. Then find the `Fecha de creación` fields under `Fecha`.
- Set its two inputs to the earliest and latest `Fecha de creación` dates from the current workbook, formatted `DD.MM.YYYY` for SAP. A missing or undated workbook stops before changing the browser.
- Call `webgui.steps.set_center_and_creation_dates(page, workbook_path)` with an authenticated page. Use WA for this pass; only after the entire WA process is completed may the same flow be repeated for WE. This does not press `Ejecutar` or `Anular`.

## Step 3 — PDA operation codes

- `webgui.steps.operation_codes_from_workbook(workbook_path)` reads only the current file's `Operación PDA` column, preserving leading zeroes and unique order; it rejects missing files, missing columns and invalid rows. The supplied WA has 1,260 distinct valid codes; **do not include WE in this pass**.
- `webgui.steps.upload_pda_operations(page, workbook_path)` requires an empty cockpit selection, opens its multiple-selection dialog, writes the codes to the clipboard, uploads them, verifies the exact count on `Seleccionar valores ind. (N)`, and presses `Tomar (F8)` to return. The isolated session showed WA count 1,260 before F8. This does not press the cockpit's `Ejecutar` or `Anular`.

## Step 4 — Execute and expand the process tree

- After selecting only the current workbook, `webgui.steps.execute_pda_report(page, workbook_path)` checks center `AI09`, the workbook's creation dates, its first PDA code, and the active multiple-selection indicator before clicking `Ejecutar`. It waits for the expected `Operaciones PDA` count and expands `Procesos → Proceso de troceado` to show individual operations.
- The user subsequently selected WE for the current pass. In the isolated session, the WE-only report showed 1,260 operations. This is a list count, **not** a count of operations still needing annulment. Do not click `Anular` based on an estimated count or the color of screenshot icons; identify and verify the live target rows first.

Later steps await the user's instructions.
