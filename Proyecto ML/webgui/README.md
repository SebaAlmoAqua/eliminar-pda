# SAP WebGUI PDA annulment — full flow

This folder documents and implements the browser path for annulling SAP PDA operations (`WA` or `WE`) delivered one workbook at a time. The existing `bot/` automation remains unchanged. Add only steps the user has supplied and verified; never infer a later SAP action from a screenshot of an earlier screen.

## Entry points

| Entry points | Where |
| --- | --- |
| Batch runner (prepare + annul) | `Automatizar-sap/eliminacion-sap/sap_annul_batch.py` |
| Reusable step helpers | `webgui.steps.select_pda_cockpit`, `set_center_and_creation_dates`, `operation_codes_from_workbook`, `upload_pda_operations`, `execute_pda_report`, `annul_pda_operation` |
| Workbook reader (dates/type) | `bot/controller/allowlist.py` → `load_workbook_data` |

One run = one workbook. Never mix `WA` and `WE` in the same upload; the runner rejects a mixed or unknown `Tipo de documento`.

## Run (one command)

Deliver the workbook to `Automatizar-sap/eliminacion-sap/` and run:

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe "Automatizar-sap\eliminacion-sap\sap_annul_batch.py" "<workbook>" --session <agent-browser session>
```

Add `--dry-run` to prepare the report and read the full tree without annulling.

### GUI

Double-click `Automatizar-sap/eliminacion-sap/Eliminar-PDA.bat` (or run `sap_annul_gui.py`). Pick the WA or WE file and it shows `Tipo · N operaciones · rango de fechas`; `Ejecutar` starts the same runner and streams its log. The status line reports the selected file, `Esperando login en SAP`, preparation steps, `Anulando N/M`, and the final result. `Solo verificar (--dry-run)` is checked by default; uncheck it to annul for real. `Cancelar` stops the run (already-annulled operations stay saved and the next preflight re-reads the tree), and `Abrir log` opens `%TEMP%\sap_annul\<slug>.log`. Startup, reader-thread and Tk callback errors surface as a dialog and a log line instead of disappearing.


If the active tab already shows this workbook's report, the script uses it. Otherwise it prepares the cockpit by itself:

1. Navigates to the PDA cockpit from the report, the selection screen, or SAP Easy Access (SAP logo → favorite `Cockpit de datos de proceso` → radio `Cockpit de datos PDA`).
2. Sets `Centro Necesarios` to `AI09`.
3. Clears a leftover `Operación PDA` selection, if any.
4. Uploads the workbook codes and verifies the exact count on `Seleccionar valores ind. (N)`.
5. Fills both creation dates by id from the workbook and presses `Ejecutar`.
6. Expands `Proceso de troceado`.
7. Runs the complete preflight inventory and annuls in tree order.

The code count and the creation-date range are read from each workbook; nothing is fixed to 265 operations or to `04.11.2026 .. 06.11.2026`. The report heading `N  Operaciones PDA` must match the workbook count, and both dates are the workbook's own min and max.

No credentials are stored. If the agent-browser session has no live browser, the command opens a headed window at the SAP URL and waits for a manual login (`--login-timeout`, default 900 s); once the logon screen is gone it continues by itself. If the session is already logged in, there is no wait. Steps 1–6 below describe the same sequence manually, for reference and troubleshooting.

## Prerequisites

- A SAP WebGUI tab already authenticated at `.../sap/bc/gui/sap/its/webgui?sap-client=300&sap-language=ES`.
- Exactly **one** open tab matching `sap-client=300`. The runner refuses otherwise.
- `agent-browser` session name for that tab (used to resolve the CDP URL), or `--cdp` / `SAP_CDP_URL`.
- Working directory with the project venv; `openpyxl` and Playwright installed.

## Step 1 — Reach the PDA cockpit

From SAP Easy Access, double-click the favorite row `Cockpit de datos de proceso` (row 1 of `tree#C105-mrss-cont-none-...`). It opens `Softproviding Core - Cockpit de datos de proceso`.

Then select the radio `Cockpit de datos PDA` under `Área`, or call `webgui.steps.select_pda_cockpit(page)`. Expected screen: `Softproviding Core - Cockpit de datos PDA`.

Do not climb through `{/SPDGS/DP_RUNTIME} Iniciar proceso DPS`: that only opens the DPS scenario tree, not the cockpit.

## Step 2 — Center and creation dates

- `Centro Necesarios` = `AI09` (field `M0:46:::1:34`). The center sticks; it does not need to be re-typed once set.
- `Fecha de creación del registro` (two fields, `M0:46:::22:34` and `M0:46:::22:59`) = the workbook's earliest and latest `Fecha de creación`, formatted `DD.MM.YYYY`.
- Fill the dates **immediately before** `Ejecutar`, by exact element id. The value-help/role-based path (`get_by_role("textbox", name="Fecha de creación")`) resolves to the right field but its value does not persist to `Ejecutar`; observed as `09.11.2026` + empty. Verified working sequence: `page.locator("#M0:46:::22:34").fill(start)` / `#M0:46:::22:59` → `Ejecutar`.
- `webgui.steps.set_center_and_creation_dates(page, workbook)` implements the intended pair; when it leaves the fields stale, refill them by id as above before running.

## Step 3 — Clear any leftover multiple selection

`Operación PDA` (`M0:46:::2:34`) is a multi-value field. A previous run can leave hundreds of stale values (observed: 264 values from the WA pass).

1. Open the dialog with the field's selection button `M0:46:::2:78` (title `Selección múltiple`; `Selección múltiple (activa)` means values are already loaded).
2. Confirm the dialog heading is `Selección múltiple para Operación PDA`. Clicking the wrong row (for example `Grupo de documentos`) opens the wrong dialog — close it with `[title="Cerrar"]` and retry.
3. Clear all with `M1:48::btn[16]` (`Borrar selec.(todo)`), then confirm `M1:48::btn[8]` (`Tomar`, F8).
4. Verify the tab collapses to `Seleccionar valores ind.` with no count, and `M0:46:::2:34` is empty.

## Step 4 — Upload the workbook codes

1. `webgui.steps.operation_codes_from_workbook(path)` returns the file's distinct `Operación PDA` codes in order, preserving leading zeroes.
2. Open the `Operación PDA` multiple-selection dialog (`M0:46:::2:78`).
3. Write the codes to the clipboard (`\r\n`-joined) and click the clipboard upload `M1:48::btn[24]`.
4. Wait for the tab label `Seleccionar valores ind. (N)` with exactly `N` = workbook code count. A different count means a stale selection was not cleared.
5. Confirm with `Tomar (F8)` (`M1:48::btn[8]`); the field shows one code and the button title becomes `Selección múltiple (activa)`.

`webgui.steps.upload_pda_operations(page, workbook)` performs steps 2–5 and refuses a non-empty cockpit selection, so Step 3 must run first when the screen was reused.

## Step 5 — Execute the report and expand the tree

- Refill the two creation dates by id (Step 2), then press `Ejecutar` (`get_by_role("button", name=/^Ejecutar/)`).
- Wait for the heading `N  Operaciones PDA` (note the non-breaking space) matching the workbook count. Observed: `265  Operaciones PDA` for both files.
- Expand `Proceso de troceado`: click the `Desplegar nodo` span of its `[role="row"]`, not `Nivel 1 Comprimidos` (a locator that no longer resolves on this screen). `webgui.steps.execute_pda_report` performs the equivalent clicks and waits for `Nivel 1 Desplegado`.
- The operation tree is discovered at runtime; it is not a fixed id. This session it was `tree#C145` for WE (the WA report used a different id). The tree must expose a `_vscroll` sibling — that is how the runner finds it.

## Step 6 — Annul with the batch runner

```powershell
$env:SAP_CDP_URL = (agent-browser --session <session> get cdp-url | Select-Object -Last 1)
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe "Automatizar-sap\eliminacion-sap\sap_annul_batch.py" "Automatizar-sap\eliminacion-sap\WE 25-26-27.xlsx" --session <session>
```

Add `--dry-run` for a read-only preflight (full inventory, no clicks). Expected preflight lines: `tree=... operations=N`, `preflight inventory: present=N already_done=N missing=N of N`, `starting: red=..., green=...`.

What the runner does:

1. Reads the workbook, derives `WA`/`WE`, the codes and the creation-date range; rejects mixed, duplicate or empty input.
2. Resolves the CDP URL, requires exactly one `sap-client=300` tab, and discovers the operation tree and its scrollbar.
3. If no report is open, or the open report does not contain every workbook code, prepares the cockpit and re-runs the report (see Run above).
4. Reads the **complete** tree top-to-bottom before any click. If the open report lacks workbook codes it re-runs the report; a code still absent that this workbook already annulled (state `done`) is counted as annulled, and a code absent that was never annulled is skipped with an `ALERT:` log line while the rest of the workbook runs.
5. Walks the tree in observed order (top to bottom) and, per code: positions the row, asserts the icon is green, opens the detail by double-clicking the operation button, waits for the detail title `... Operación PDA <code> - ...`, asserts `Anular` exists and enabled, then clicks `Anular` once. Opening the detail can re-render the virtual tree away from the row: a row that is no longer rendered (`status_icon` → `None`) is tolerated, because the verified detail title plus a fresh enabled `Anular` are the guard; only a visible non-green icon blocks.
6. Postcondition: red icon (`#_SAPGUI-icons_1_s_b_bokd` → `#_SAPGUI-icons_1_s_b_ston`) **and** `Anular` absent. The `Con éxito` message is not required.
7. A failure after the click (postcondition unproven) is uncertain: it is recorded in `uncertain` and stops the run with no retry. A click that provably did nothing (still green, `Anular` still present) is re-issued once — that is a no-op, not an uncertain annulment. A failure **before** any click (guard, locator or positioning) records no state, logs `ALERT: <code> skipped after pre-click guard (<error>); no click was issued`, and the run continues with the next code; five consecutive pre-click failures stop the run. A verified detail with **zero** `Anular` actions is not annullable: it is recorded in `blocked`, logs `ALERT: <code> skipped as not annullable (<reason>); no click was issued`, and the run continues without counting toward the five-consecutive limit. The next run reconciles an uncertain code against the live tree before any click: red counts as annulled, green goes through the normal guarded click.
8. Final pass re-reads the full tree and fails if any workbook code still present is not red; absent codes already annulled in state are counted as annulled, never-annulled absent codes are listed in an `ALERT:` line, and the `FINAL:` summary reports `blocked=N` for codes SAP will not annul (no `Anular`) and `skipped=N` for pre-click guard skips. A blocked code that shows red in the final tree is removed from `blocked`.

RESB message errors are expected and harmless: "ese error da igual, lo importante es poder anular".

## Safety rules (non-negotiable)

- Verify each operation before exactly one annulment click.
- Never retry an uncertain result blindly; the next run reconciles it against the live tree first.
- Never bypass WDAC/FortiEDR or the browser session.
- Annul in observed tree order; no reordering, no parallelism.
- Never use `Finalizar`; the SAP logo (`cuaheader-logo`) returns to SAP Easy Access safely.
- Do not treat `Borrado = No` as annulment proof; it stays `No` after a successful annulment.

## State and logs

Per workbook, under `%TEMP%\sap_annul\`:

- `<slug>.state.json` — `done` (code → `annulled` / `already_red`), `uncertain`, `missing` and `blocked` (code → reason).
- `<slug>.log` — timestamped run log.

Resume is per file: re-running the same workbook skips codes already `annulled`. Codes in `blocked` are skipped without opening their detail; delete the state file to retry them. A non-empty `uncertain` list is reconciled against the live tree on the next run (red = annulled, green = normal guarded click); a code absent from the report is logged as an `ALERT:` and left in `uncertain` without stopping the run. Codes absent from the tree scan that state already marks annulled are counted as annulled (no alert); the remaining absent codes go to `missing`, are logged as an `ALERT:` and are skipped, so the rest of the workbook still runs. When the prior run left an uncertain result, the report is re-executed first so the tree is rendered fresh, never reused from the stale page.

## Tree traversal notes

- The tree is virtualized: only rows with `getBoundingClientRect().height > 0` exist. 49–51 operation buttons are in the DOM at once for 265 operations.
- Positioning uses absolute proportional thumb drags plus a bounded keyboard sweep. For large gaps the sweep uses `PageUp`/`PageDown` (arrows only within 12 rows): in a 649-row tree the whole scrollbar travel is ~126 px, so a 9 px nudge is ~46 rows and arrow-only convergence is impossible.
- Inventory sweep uses `PageDown`, not track clicks: repeated track clicks skipped rows on `tree#C145` (partial reads). A `PageDown` sweep reads **265/265 in 33 presses**, +8 rows per press.
- Operation nodes are the 10-digit buttons whose id contains `&Hierarchy#i`; material numbers use column ids like `C          5#i`. `operation_rows` filters on the hierarchy discriminator and falls back to all 10-digit nodes only if the layout differs.
- After acting, the detail view can re-render the tree; always re-position before re-reading an icon.

## Gotchas

- **Encoding**: accented literals passed through PowerShell heredocs get mangled (`Operación` → `Operaci?n`), producing false locator timeouts. Run scripts from UTF-8 files with `$env:PYTHONIOENCODING = "utf-8"`.
- `get_by_role("button", name=<code>, exact=True)` must match exactly one element; a second match (table cell + tree) stops the preflight.
- `Atrás (F3)` does nothing on the report/detail screen; use the SAP logo to return to Easy Access.
- The report heading contains a non-breaking space: match `265\u00a0Operaciones PDA`, not a plain space.

## Verified evidence

- `WA 25-26-27.xlsx`: `FINAL: 265/265 red; annulled=264; already_red=1; uncertain=0`. One `RETRY-CLICK` (`2884320252`) proven a no-op.
- `WE 25-26-27.xlsx`: `265 codes, type=WE`; report `265  Operaciones PDA`; `FINAL: 265/265 red; annulled=265; already_red=0; uncertain=0`. A follow-up dry-run re-read the whole tree: `265/265 present, 0 green`.
- `WA LOTE 0241-42-43-44.xlsx` (649 codes): after an aborted run left the detail of `2901814273` open, the preflight still read the full tree (`649/649 present, red=261, green=388`, no `ALERT`), `position_code` brought that operation into view in 32 s with the `PageUp`/`PageDown` sweep, the detail title matched and `Anular` was present and enabled. The earlier `Could not bring exact operation ... into view` and `detail icon changed` failures no longer occur.
- `2026-11-10` — automatic preparation and login wait, live: session at `Entrada al sistema`; the command logged `SAP login required: log in in the opened window (waiting up to 900s)`, detected the manual login (`login detected; continuing`), set `AI09`, uploaded `265` codes, filled `04.11.2026 .. 06.11.2026`, ran `Ejecutar`, expanded `Proceso de troceado` and read `complete preflight inventory: 265 / 265`, `starting: red=265, green=0`. Read-only `--dry-run`; no annulment clicks. A second run with the session dead opened a headed window by itself and waited for the login.

## Archived batch runner

- `sap_we_batch_223-224_2026-11-06.py.backup` is a byte-for-byte, SHA-256-verified backup of the temporary Playwright runner that completed the separate 272-code WE 223-224 report. It is an archive, not a maintained entry point; `sap_annul_batch.py` replaces it.
- The snapshot hard-codes absolute paths, CDP port, SAP element ids and two operation codes. Do not execute it unchanged. It can issue irreversible SAP annulments if executed.
