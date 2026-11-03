# WebGUI workflow
Objective: Preserve user-supplied SAP WebGUI steps as a separate, incremental path without replacing the existing bot.
Branch: `feat/webgui-workflow` | Delivery: `ask-on-risk` | Runner: `..\.venv\Scripts\python.exe -m pytest` from `Proyecto ML` | Forecast: <200 authored lines.

## Specs

- S1: "crear una carpeta dentro del proyecto donde estos paso te los voy a ir diciendo cosaque nunca se pierdan". Create `Proyecto ML/webgui/` and retain the numbered steps as they arrive; do not invent later steps.
- S2: "1 ... seleccionar aqui Cockpit de datos pda". On the observed `Softproviding Core - Cockpit de datos de proceso` screen, select the radio named `Cockpit de datos PDA`, then confirm the `Softproviding Core - Cockpit de datos PDA` screen. Test the first step without SAP access.
- S3: "crear una nueva forma de realizar esto sin borrar lo otro". Keep `Proyecto ML/bot/` untouched; this first WebGUI step must not execute the report or click `Anular`.
- S4: "Escribir y busca el centro de la imagen deberia aparecer un modal/submenu donde parecen varios centros cuando escribre AI aparecen todos los centro en ese menu. Sleccionado el centro mas abajo tienes que buscar [Image 2] fecha y fecha de creacion aqui [Image 3] en esos dos inputs teienes que colocar el rango de fechas que esten en los archivos wa y we la columna dentro del archivo se llama fecha de creacion mode." Select the illustrated `AI09` center from the suggestions, then set the two `Fecha de creación` range inputs from the earliest and latest dates across supplied WA/WE workbooks. Assumption: “mode” is a transcription artifact, not a distinct header. Do not run the search.

## Tasks

- T1 [S1-S3] inline; verified; commit: `6be3d90`. Route: one bounded step and test; no writer trigger. Checks: observed RED, focused pytest, offline suite, structural readback. Risk: no existing bot changes; browser action limited to radio selection.
- T2 [S4] inline; offline verified; commit: `4584bd0`. Route: separate additive step reusing `load_workbook_data`, with no existing bot edits. Checks: observed RED on missing import, GREEN 5 focused tests, offline suite 341 passed; live selectors remain unverified until authorized session inspection. No local WA/WE books are present.

## Log

- L1 (2026-11-03): buenaa pordemos un codigo que realice estos pasos siempre son los mismos pasos a realizar es mecanico esto crea una carpeta dentro del proyecto donde estos paso te los voy a ir diciendo cosaque nunca se pierdan  ,  1 [Image 1] seleccionar aqui Cockpit de datos pda
- L2: Earlier user constraint: "crear una nueva forma de realizar esto sin borrar lo otro". The authorized SAP session was inspected read-only; the radio and resulting headings are accessible. Later steps await the user's instructions.
- L3: RED: `tests/test_webgui_steps.py` failed at collection (`ModuleNotFoundError: webgui`). GREEN: two focused tests passed. Offline suite: 338 passed, 0 failed. Agent-browser live read-only inspection confirmed the radio and resulting heading. No report, PDA, or void action was performed. Next: await the next user-supplied step.
- L4: Work-unit commit `6be3d90` holds the first WebGUI step, its tests, and this document. Native RDD mode and assessment were unavailable (`gentle-ai.exe`: access denied); no review claim is made. The repository has no committed baseline for its pre-existing bot, which remains untracked and untouched.
- L5 (2026-11-03): Switch to ponytail okaa una vez selecionador cockpit de datos pda : [Image 1] Escribir y busca el centro de la imagen deberia aparecer un modal/submenu donde parecen varios centros cuando escribre AI aparecen todos los centro en ese menu. Sleccionado el centro mas abajo tienes que buscar [Image 2] fecha y fecha de creacion aqui [Image 3] en esos dos inputs teienes que colocar el rango de fechas que esten en los archivos wa y we la columna dentro del archivo se llama fecha de creacion mode. The attached screenshots show AI09, a center suggestion row, and two Fecha de creación inputs. No local WA/WE .xlsx was found in `Proyecto ML`.
- L6: RED: focused pytest import failed before the new function existed. GREEN: 5 focused tests passed; full offline suite: 341 passed. The WA/WE paths are explicit inputs; no production workbooks were opened, no SAP session used, and neither Ejecutar nor Anular was clicked. Screen-derived locators need live read-only validation.
