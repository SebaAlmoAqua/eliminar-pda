# Colab Lab — Offline Analysis for PDA Void Captures

## Role

Google Colab is an **offline lab**, not the production bot. The Windows bot owns screenshots, mouse, keyboard, and SAP. Colab analyzes exported captures and logs.

```text
PC (Windows bot)
  screenshots / crops / logs / errors
        │
        ▼
  zip or Google Drive
        │
        ▼
  Google Colab (EDA, experiments)
        │
        ▼
  optional advisory artifacts (never replace Excel allowlist)
```

---

## Where Colab Helps

### 1. Capture EDA

Given bot-written captures:

```text
captures/{run_id}/
  0001_VERIFY_SCREEN.png + .json
  0002_CLICK_ANULAR.png + .json
  ...
```

In Colab you can:

- Browse large image sets quickly
- Color / state histograms
- HSV threshold exploration (advisory only)
- Variation across runs / DPI

### 2. Dataset scaffolding (later levels)

If Level 1+ needs training data: crop icons → label → train → export model. **Not Phase 1.**

### 3. Experiments without breaking prod

OCR trials, color spaces, detectors — notebooks only. No desktop control from Colab.

---

## Where Colab Must Not Be Used

### Production bot

Automation needs live screenshots, mouse, and the plant desktop. Colab runs remotely and **cannot control the PC**.

Do not:

- Drive SAP or pyautogui from Colab
- Replace Excel allowlist with model scores
- Deploy YOLO/torch into the Level 0 runtime in this change

---

## Phase 1 Colab Scope (this change)

| In | Out |
|----|-----|
| EDA notebook under `colab/` | torch / YOLO / CNN training |
| pandas / Pillow / matplotlib | Desktop / SAP control |
| Read-only seed PNGs from `Automatizar-sap/.../iter/` | Authorizing voids |
| Optional `thresholds_advisory.yaml` stub | Replacing `config` business gates |

See `colab/requirements-colab.txt` and `colab/pda_void_eda.ipynb` (PR4 / Phase 5).

---

## Recommendation

| Environment | Owns |
|-------------|------|
| **`Proyecto ML/` on Windows** | Level 0 bot, FSM, allowlist, capture, audit |
| **Colab** | Offline EDA and future perception experiments |

Bot generates data; Colab analyzes it. Production stays simple and fail-closed.
