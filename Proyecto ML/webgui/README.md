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

## Step 5 — WE annulment (partially observed)

- The user specified **only operations that are not red**. Expanding the tree shows operation icons; resizing the split view exposes `Anular` in the selected operation's detail pane, not in the 1,260-row table toolbar. Verify the code belongs to the WE workbook and the detail says `Tipo de documento: WE` before acting. A green icon in the observed SAP tree used a positive SVG icon; red used a negative one.
- Exactly one eligible WE operation, `2878769126`, was clicked with `Anular` in the authorized session. SAP showed a success message, its tree icon changed to negative/red and `Anular` disappeared. `Borrado` stayed `No`, so that field must not be treated as annulment proof. The remaining target count and safe full-list traversal are not verified; no bulk annulment is implemented or authorized by this step record alone.
- SAP's custom scrollbar does move through the tree, but a read-only PageDown sweep covered only 1,256 of the 1,260 WE workbook codes. Do not treat the partial green count as the total or use that sweep to drive bulk annulment.
- `webgui.steps.annul_pda_operation(page, allowed_codes, code, doc_type)` handles **one** already-open detail. `doc_type` is `"WA"` or `"WE"` and must be passed explicitly; any other value raises before touching the page. It checks workbook membership, title/code, green tree icon, the matching document type and available `Anular` button before a single click; it waits for a matching success message, red icon and vanished button. An unknown outcome must stop the caller without retrying. The caller must scroll the detail table to the top before this check and separately navigate to the next operation. No complete batch traversal is implemented here.

Later steps await the user's instructions.
