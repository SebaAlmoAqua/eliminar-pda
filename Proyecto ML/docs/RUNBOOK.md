# RUNBOOK — Level 0 PDA Void (Proyecto ML)

Plant ops guide for Softproviding Core **Operación PDA** void. Fail-closed. Excel decides.

## Pre-flight

1. SAP GUI open; Softproviding Core focused (right pane if split).
2. List of PDA ops visible; green rows = candidates.
3. Allowlists current on disk:
   - `Automatizar-sap/eliminacion-sap/WA.xlsx`
   - `Automatizar-sap/eliminacion-sap/WE.xlsx`
4. Calibration present: `Proyecto ML/configs/calibration.json`  
   If DPI/layout changed → `python "Proyecto ML/bot/calibrate_cli.py"` or `deploy/rpa-pda-void/calibrate.bat`.
5. Python deps: `pyyaml`, `openpyxl`, `pyautogui` (live run).
6. FAILSAFE: move mouse to **screen corner** to abort pyautogui.

## Pilot batch (N rows)

Recommended first pilot: **N = 3–5** (override with `--max-rows`).

```powershell
cd <repo-root>
python "Proyecto ML/bot/run_void.py" --max-rows 5
```

Or double-click `deploy/rpa-pda-void/start.bat` (shim → same entry).

### Steps

1. Focus Softproviding list window.
2. Place mouse on **center of first green PDA cell**.
3. Start script; do not move mouse until pause/STOP.
4. After `batch_size` (default 15) voids/attempts → **RE-ANCHOR**: reposition on next green row, Enter.
5. On STOP: read console reason + `Proyecto ML/logs/result_*.json`.

## Row anchor mode

Config `controller.row_index_mode` (default **`anchor_is_row0`**):

- **`anchor_is_row0`** — place mouse on the **first green PDA row to void**. Row `i` uses `Y = anchor_y + i * row_h`.
- **`legacy_skip_anchor`** — old deploy offset: first void at `anchor_y + 1 * row_h`.

## Exit codes (`run_void.py`)

| Code | Meaning |
|------|---------|
| 0 | Success / normal end / batch ended with `no_detail` skips only |
| 1 | Fatal preflight (missing calibration, empty allowlist) |
| 2 | `capture_required_fail` (write fail or PNG too small) |
| 3 | `off_allowlist` or `title_mismatch` |
| 4 | `abort` / `unexpected_popup` / `no_sap_rect` / `focus_lost` |
| 5 | Other STOP reasons |

## STOP paths (expected fail-closed)

| Condition | Behavior | Operator action |
|-----------|----------|-----------------|
| Bad start title (not Softproviding Core) | STOP exit 3, no clicks | Focus SAP; retry |
| No detail after open+nudge | skip row / continue | Check row height / anchor |
| op ∉ WA∪WE | **no Anular**, STOP exit 3 | Confirm Excel; do not force void |
| confidence &lt; floor | STOP | Level 0 floor is 0.0; raise only with perception |
| Unexpected popup keywords | STOP exit 4 **before** Anular | Clear dialog manually |
| Focus/title lost or no Softproviding rect | STOP exit 4 before Anular | Refocus SAP list/detail |
| `capture_required` write fail / tiny PNG | STOP exit 2 **before** Anular | Disk/permissions; real screenshots required |
| batch_size reached | RE-ANCHOR pause | Reposition mouse |
| FAILSAFE corner | Abort | Intentional kill switch |

Never click **Finalizar**, back chevron, or unrelated toolbars.

**Screenshots:** live runs grab the Softproviding window region (Pillow). Captures below min size (default 16×16 / 200 bytes) are rejected when `capture_required` is true — no 1×1 placeholders in evidence.

## Capture check (audit)

After a run:

```text
Proyecto ML/captures/{run_id}/{seq}_{state}.png
Proyecto ML/captures/{run_id}/{seq}_{state}.json
Proyecto ML/logs/audit_{run_id}.jsonl
Proyecto ML/logs/result_{run_id}.json
```

JSON fields: `op`, `fsm_state`, `ts_iso`, `confidence`, `image_sha256`, `calib_id`, `config_id`, `status`, `reason`, `window_title` — **no passwords/secrets**.

Reconstruct voided / skipped / stopped from `result_*.json` → `counts` + lists.

Seeds under `Automatizar-sap/.../_eda_profile/iter/*.png` are **read-only**; bot must not write there.

## Rollback to deploy legacy

If ML entry misbehaves:

```bat
cd deploy\rpa-pda-void
python batch_flow.py
```

Notes:

- Legacy `batch_flow.py` has **no** Excel allowlist gate (pre-hardening). Prefer fixing ML.
- Excel WA/WE remain untouched.
- Drop local `Proyecto ML/captures/` / `logs/` if needed; no business data loss.

## Colab / offline EDA

See `Proyecto ML/colab/` — profiles captures only; **no** desktop/SAP control; **no** torch/YOLO required.

## Out of scope this level

Level 1+ CV prod, YOLO/CNN, LLM/RL, Hub, allowlist-from-model, Down-nav default.

## Contacts

Plant TI Magallanes — escalate SAP GUI / network issues per AGENTS.md (MDA / Netlan as applicable).
