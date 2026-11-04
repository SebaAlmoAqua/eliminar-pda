# Proyecto ML — Vision-Hardened PDA Void (Level 0)

Canonical home for Softproviding Core **Operación PDA** void automation (Magallanes ops).

Excel remains business truth; perception never authorizes a void. Fail-closed.

## Home and entry

| Item | Path |
|------|------|
| **Code home** | `Proyecto ML/` (this tree) |
| **Runtime entry** | `bot/run_void.py` |
| **Config** | `configs/config.yaml` |
| **Calibration** | `configs/calibration.json` |
| **Allowlists (truth)** | `Automatizar-sap/eliminacion-sap/WA.xlsx`, `WE.xlsx` |
| **Captures / logs** | `captures/`, `logs/` (gitignored runtime) |
| **Offline lab** | `colab/` (EDA only; no desktop control) |
| **Ops docs** | `docs/MIGRATION.md`, `docs/RUNBOOK.md` |
| **Legacy deploy** | `deploy/rpa-pda-void/` — thin launcher + frozen `batch_flow.py` rollback |

```powershell
python "Proyecto ML/bot/run_void.py" --max-rows 5
# or: deploy\rpa-pda-void\start.bat
```

## Layout

```text
Proyecto ML/
├── Arquitectura.md      # Design philosophy (normalized brief)
├── Colab.md             # Offline lab role (normalized brief)
├── README.md            # This file
├── bot/                 # FSM, actions, allowlist, capture, run_void
├── configs/             # config.yaml + calibration.json
├── captures/            # Runtime PNG+JSON per run_id
├── logs/                # Runtime audit
├── colab/               # Offline EDA (no torch)
├── docs/                # MIGRATION, RUNBOOK
└── tests/               # Offline gates
```

## Level 0 principles

1. **Allowlist first** — WA then WE; off-list → no Anular → STOP.
2. **Chrome allow-set only** — select, dblclick, Anular (frac), Enter, go_to_list. Never Finalizar / back / unrelated toolbar.
3. **Title assert** before Anular.
4. **Y-offset navigation** + human re-anchor every `batch_size` rows.
5. **Capture + audit** for reconstructable runs (`capture_required` fail → STOP before Anular).
6. **FAILSAFE** — move mouse to corner to abort.

## Non-goals (this change)

- Level 1+ CV in production (HSV/OCR/template as adapters later)
- YOLO / CNN / torch in the bot or Colab Phase 1 deliverable
- LLM or RL controlling the UI
- Hub / medallion pipelines
- Colab → desktop control
- Replacing Excel allowlist with model scores
- Pack-builder; sibling dual-build (`sap-pda-list-nav-and-red-verify`)
- Down-arrow as default navigation

## Quick config check

```powershell
python -c "import yaml; yaml.safe_load(open(r'Proyecto ML/configs/config.yaml', encoding='utf-8')); print('config ok')"
```

## Docs

- [Arquitectura.md](./Arquitectura.md) — perception vs decision, FSM, levels
- [Colab.md](./Colab.md) — offline lab boundaries
- [docs/MIGRATION.md](./docs/MIGRATION.md) — port map deploy → ML

## Offline tests

```powershell
python -m pytest "Proyecto ML/tests" -q
```

## Skill

Agent skill `skills/sap-pda-void-flow` — canonical paths under `Proyecto ML/`; deploy is shim only.
