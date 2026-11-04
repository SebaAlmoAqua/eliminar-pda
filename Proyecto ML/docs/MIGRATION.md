# Migration Map — deploy / Automatizar-sap → Proyecto ML

Port of Level 0 Softproviding PDA void into **`Proyecto ML/`**. Excel allowlists stay the business source of truth and are **not rewritten**.

## Port map

| Source | Action in this change |
|--------|------------------------|
| `deploy/rpa-pda-void/batch_flow.py` | Port logic → `bot/run_void.py` + `bot/controller/*` (PR2–PR3). Keep file **frozen** for rollback. |
| `deploy/rpa-pda-void/calibrate.py` | Port → `bot/calibrate_cli.py` writing `Proyecto ML/configs/calibration.json` (PR2). |
| `deploy/rpa-pda-void/start.bat` | Thin launcher → ML entry (PR4). |
| `deploy/rpa-pda-void/WA.xlsx`, `WE.xlsx` | **Not authoritative.** Prefer Automatizar-sap paths in config. Deploy copies may lag. |
| `Automatizar-sap/eliminacion-sap/WA.xlsx`, `WE.xlsx` | **Business truth** — read-only allowlists (`paths.wa` / `paths.we`). |
| `Automatizar-sap/.../iter/rpa_void_loop.py` | Allowlist patterns → `bot/controller/allowlist.py` (PR2). |
| `Automatizar-sap/.../iter/batch_flow.py` | Historical only — not canonical after cutover. |
| `_eda_profile/anular_button_coords.json` + `rpa_calibration.json` | Seed → `configs/calibration.json` (PR1 done). |
| `_eda_profile/iter/*.png` | Read-only Colab / offline seeds (`paths.seed_captures`). |
| `Proyecto ML/Arquitectura`, `Colab` (extensionless briefs) | Normalized → `Arquitectura.md`, `Colab.md` (PR1). |
| `skills/sap-pda-void-flow/SKILL.md` | Canonical path → ML entry + configs (PR4); hard rules unchanged. |

## Deploy freeze / shim

After PR4:

- `deploy/rpa-pda-void/` is a **thin launcher + frozen legacy**, not a second feature branch.
- **No dual-write** of new FSM/capture features into deploy Python.
- Rollback: run frozen `batch_flow.py` (or restore pre-shim `start.bat`) without touching Excel.

## What stays untouched

| Asset | Policy |
|-------|--------|
| WA.xlsx / WE.xlsx content | Immutable business lists — bot only reads |
| SAP GUI / Softproviding | External system |
| Main `openspec/specs/sap-pda-void-flow` | Delta merge on **archive**, not during apply |
| Sibling change `sap-pda-list-nav-and-red-verify` | Not advanced for Phase 1 |

## Target module map

| ML module | Responsibility | Must not |
|-----------|----------------|----------|
| `bot/controller/fsm.py` | States, ERROR→STOP, gate Anular | I/O |
| `bot/controller/actions.py` | pyautogui chrome allow-set | Membership |
| `bot/controller/allowlist.py` | WA→WE `contains(op)` | UI |
| `bot/capture/factory.py` | PNG + sibling JSON + hash | Authorize void |
| `bot/sap_window.py` | title / rect / frac math | Policy |
| `bot/logging_audit.py` | Reconstruct run | Secrets |
| `bot/run_void.py` | Wire config + FSM + actions + capture | — |
| `configs/*` | Knobs + calib seed | Hardcoded plant secrets |

## Config path convention

`configs/config.yaml` paths are **relative to repo root** (parent of `Proyecto ML/`), so the same file works from plant checkouts:

```yaml
paths:
  wa: Automatizar-sap/eliminacion-sap/WA.xlsx
  we: Automatizar-sap/eliminacion-sap/WE.xlsx
  calibration: Proyecto ML/configs/calibration.json
```

## Cutover sequence (ops)

1. **PR1** — Tree, config, calib seed, docs (this foundation).
2. **PR2** — FSM + allowlist + actions + window (offline tests).
3. **PR3** — Capture factory, audit, `run_void` entry.
4. **PR4** — Deploy shim, skill update, RUNBOOK, Colab EDA.
5. Pilot N rows per RUNBOOK; keep deploy legacy available.
6. Archive SDD change → merge openspec delta when verified.

## Rollback

1. Point `start.bat` back to frozen `batch_flow.py` (or run it directly).
2. Disable ML entry; drop local `captures/` / `logs/` if needed.
3. Excel files remain valid and unchanged.

## Non-goals during migration

Level 1+ CV prod, YOLO/torch, LLM/RL, Hub, Colab-driven desktop, allowlist replacement, pack-builder, Down-nav default.
