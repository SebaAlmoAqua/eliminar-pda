# Architecture — PDA Void Automation (Computer Vision Path)

## Executive Summary

Build a robust automation for voiding PDA operations using a hybrid architecture:
rules first, classical computer vision next, and machine learning only when metrics justify it.

Core philosophy:

> **AI does not decide; AI only perceives.**

Business logic stays deterministic and Excel-governed (allowlist). Vision answers questions such as:

- Where is the row?
- Is it green or red?
- Where is the **Anular** button?

It never answers:

- Should this operation be voided?

---

## Design Principles

1. **Separate perception from decision.**
2. **Excel is the business source of truth.**
3. **Scale from simple to complex.**
4. **Never replace rules with AI without evidence.**

---

## General Architecture

```text
               Excel (Allowlist)
                      │
                      ▼
               May this op be voided?
                      │
                      ▼
Screenshot → Vision → World Model → Controller → Mouse/Keyboard
```

Each module has a single responsibility.

---

## Components

### 1. Allowlist

Business membership only.

- **Input:** PDA operation code
- **Output:** `True` / `False`
- **Must not know:** images, coordinates, screen, clicks

### 2. Vision

Interprets the screen only (row location, red/green, Anular location, visible code). Never decides.

Example output:

```python
VisionResult(
    codigo="PDA45123",
    estado="verde",
    confianza=0.96,
    boton_anular=(...),
)
```

### 3. World Model

Represents UI as objects, not raw pixels — decouples controller logic from screen layout.

### 4. Controller

Orchestrator. No image analysis, OCR, or color logic. Receives structured facts and applies policy + FSM.

---

## Evolution Levels

| Level | Scope | Status (this change) |
|-------|--------|----------------------|
| **0 — Rules** | Relative coords, fixed `row_h`, Excel allowlist, title asserts, captures/logs | **In scope (Phase 1 ops)** |
| **1 — Classical CV** | HSV color, template matching, OCR | Out of scope (hooks only) |
| **2 — ML** | Classifiers/detectors only for perception | Out of scope |
| **3 — Avoid early** | LLM-on-screenshots, RL, rule replacement | Explicit non-goals |

### Level 0 problems to harden first

- Vertical drift / scroll
- Resolution / DPI changes
- Missed clicks
- Weak audit trail

---

## State Machine (Controller)

```text
INICIO → VERIFY_SCREEN → BUSCAR_FILA → VERIFICAR_COLOR
  → VALIDAR_ALLOWLIST → CLICK_ANULAR → CONFIRMAR → LOG → SIGUIENTE

fail → ERROR → STOP
```

Benefits: explicit flow, controlled retries, simple recovery, clear fail-closed gates.

---

## Global Screen Checks

Before any action: expected title, active window, no unexpected popups, correct panel context.

---

## Logging and Audit

Each action should record timestamp, PDA code, pre/post state, result, capture path, crop hash, confidence. Enables audit, debugging, and later datasets.

---

## External Configuration

All knobs live outside code (`configs/config.yaml`, `configs/calibration.json`):

- `controller.batch_size`, `row_h`, `retries`, `confidence_floor`, capture flags
- Paths to WA/WE Excel, captures, logs
- SAP title substrings and go-to-list fractions
- Anular `frac_xy` from calibration (window-relative)

---

## Roadmap (aligned with SDD change)

| Phase | Goal |
|-------|------|
| **1 (now)** | Level 0 home under `Proyecto ML/`: FSM, config, capture factory, audit, deploy shim |
| **2 (later)** | Classical CV adapters when metrics demand |
| **3 (later)** | ML perception only if classical CV is insufficient |

---

## Hard Rules

- AI never makes business decisions.
- Excel remains the source of truth.
- Vision only interprets the UI.
- Controller decides; actions execute chrome allow-set only.
- Every critical action is verified.
- Low confidence → STOP and human intervention (fail-closed).

---

## Conclusion

Incremental, decoupled design prioritizes stability over complexity. Start with deterministic rules and relative coordinates; add classical CV and ML perception only when evidence requires it. Keeps the system maintainable, auditable, and safe for Magallanes plant ops.
