# TDD — Proyecto ML Level 0

Strict **red → green → refactor**. Production code only after a failing test for that behavior.

## Commands

```powershell
cd <repo-root>
python -m pytest "Proyecto ML/tests" -q
# from Proyecto ML/
python -m pytest -q
```

Live / plant markers (not collected by default):

```powershell
python -m pytest "Proyecto ML/tests" -q -m live
python -m pytest "Proyecto ML/tests" -q -m "live or slow"
```

`pytest.ini` sets `addopts = -q -m "not live"`.

## Workflow

1. **RED** — write or adjust a failing test for one behavior.
2. Run pytest; confirm failure is the intended assertion (not import noise).
3. **GREEN** — minimal production change until that test passes.
4. **REFACTOR** — clean up; keep the suite green.
5. Do not bulk-rewrite without covering tests.

## Offline vs live

| Kind | What | Default suite |
|------|------|---------------|
| Offline unit | Pure FSM, allowlist, capture schema, exit codes, mocks (`NullDriver`, fake titles/rects, injected `screenshot_fn` / `image_bytes`) | Yes |
| Integration (tmp files) | Audit JSONL, Excel load via `tmp_xlsx`, VoidRunner dry paths | Yes |
| Live (`@pytest.mark.live`) | Real SAP GUI, Win32 foreground, ImageGrab of plant screen | No — opt-in |

Unit tests must never require a focused SAP window or real mouse clicks.

## Philosophy

- Excel decides membership; UI never authorizes voids alone.
- Fail-closed: capture fail, off-allowlist, title/popup/focus loss → STOP before Anular when required.
- Inject I/O (`title_fn`, `rect_fn`, `driver`, `screenshot_fn`) for determinism.
