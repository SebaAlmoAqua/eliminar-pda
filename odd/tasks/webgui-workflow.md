# WebGUI workflow
Objective: Preserve user-supplied SAP WebGUI steps as a separate, incremental path without replacing the existing bot.
Branch: `feat/webgui-workflow` | Delivery: `ask-on-risk` | Runner: `..\.venv\Scripts\python.exe -m pytest` from `Proyecto ML` | Forecast: <200 authored lines.

## Specs

- S1: "crear una carpeta dentro del proyecto donde estos paso te los voy a ir diciendo cosaque nunca se pierdan". Create `Proyecto ML/webgui/` and retain the numbered steps as they arrive; do not invent later steps.
- S2: "1 ... seleccionar aqui Cockpit de datos pda". On the observed `Softproviding Core - Cockpit de datos de proceso` screen, select the radio named `Cockpit de datos PDA`, then confirm the `Softproviding Core - Cockpit de datos PDA` screen. Test the first step without SAP access.
- S3: "crear una nueva forma de realizar esto sin borrar lo otro". Keep `Proyecto ML/bot/` untouched; this first WebGUI step must not execute the report or click `Anular`.

## Tasks

- T1 [S1-S3] inline; verified; commit: `6be3d90`. Route: one bounded step and test; no writer trigger. Checks: observed RED, focused pytest, offline suite, structural readback. Risk: no existing bot changes; browser action limited to radio selection.

## Log

- L1 (2026-11-03): buenaa pordemos un codigo que realice estos pasos siempre son los mismos pasos a realizar es mecanico esto crea una carpeta dentro del proyecto donde estos paso te los voy a ir diciendo cosaque nunca se pierdan  ,  1 [Image 1] seleccionar aqui Cockpit de datos pda
- L2: Earlier user constraint: "crear una nueva forma de realizar esto sin borrar lo otro". The authorized SAP session was inspected read-only; the radio and resulting headings are accessible. Later steps await the user's instructions.
- L3: RED: `tests/test_webgui_steps.py` failed at collection (`ModuleNotFoundError: webgui`). GREEN: two focused tests passed. Offline suite: 338 passed, 0 failed. Agent-browser live read-only inspection confirmed the radio and resulting heading. No report, PDA, or void action was performed. Next: await the next user-supplied step.
- L4: Work-unit commit `6be3d90` holds the first WebGUI step, its tests, and this document. Native RDD mode and assessment were unavailable (`gentle-ai.exe`: access denied); no review claim is made. The repository has no committed baseline for its pre-existing bot, which remains untracked and untouched.
