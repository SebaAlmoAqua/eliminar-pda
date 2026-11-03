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
- Set its two inputs to the earliest and latest `Fecha de creación` dates across the supplied WA and WE workbooks, formatted `DD.MM.YYYY` for SAP. Both workbooks must exist and contain dates; otherwise stop before changing the browser.
- Call `webgui.steps.set_center_and_creation_dates(page, wa_path, we_path)` with an authenticated page and explicit workbook paths. The center value-help dialog and adjacent creation-date fields were inspected in the authorized SAP WebGUI session. This does not press `Ejecutar` or `Anular`.

Further steps await the user's instructions.
