## Exploration: Testing Situation of Proyecto ML

### Current State

**Test suite**: 71 tests across 15 files, all passing. Test-to-source ratio is **0.46** (917 test lines / 2,007 production lines).

The project uses strict TDD (docs/TDD.md) with dependency injection for determinism — `NullDriver`, injectable `title_fn`/`rect_fn`/`screenshot_fn` allow full offline testing without SAP or Win32.

**pytest.ini**: `addopts = -q -m "not live"` — two markers defined (`live`, `slow`). No coverage tooling configured.

**Key strengths:**
- Pure FSM paths well-covered (happy path, title mismatch, off-allowlist, confidence floor, capture fail, batch re-anchor, popup detection)
- Chrome action allow-set enforced (ALLOWED_ACTIONS vs FORBIDDEN_ACTIONS)
- Exit code mapping thoroughly tested (6 tests across 5 codes)
- Allowlist normalization tested (including scientific notation)
- Capture schema and size gates tested
- Row index modes tested (anchor_is_row0, legacy_skip_anchor)
- VoidRunner dry-run integration tests for major fail-closed scenarios
- Audit lifecycle events correctly excluded from counts

**Key gaps:**
- No coverage measurement (pytest-cov not configured; optional in requirements.txt)
- VoidRunner paths NOT tested: multi-row batch, batch exhaustion → re-anchor, retry logic, `color_mode="skip_red_stub"`, `go_to_list_frac` fallback
- `_error()` and `_stop_from_error()` in fsm.py tested only indirectly
- `load_jsonl()` in AuditLog untested
- `resolve_path()` in run_void.py untested
- `assert_png_min_size()` and `png_dimensions()` untested directly (only via capture integration)
- `happy_path_events()` in fsm.py untested utility
- Edge cases: empty workbook in allowlist, NaN in normalize_op, `Rect.from_dict()`/`as_dict()` direct tests
- No tests for `main()` entry point (needs SAP); dry-run `main()` coverage exists only via calibrate_cli

### Affected Areas

| Module | Lines | Test Coverage Assessment |
|--------|-------|------------------------|
| `bot/controller/fsm.py` | 322 | Good core coverage; edge states/transitions missing |
| `bot/controller/actions.py` | 141 | Good; `PyAutoGuiDriver` correctly excluded (live) |
| `bot/controller/allowlist.py` | 137 | Good; edge cases missing (NaN, boolean, empty) |
| `bot/capture/factory.py` | 263 | Moderate; direct unit tests missing for helpers |
| `bot/logging_audit.py` | 148 | Fair; `load_jsonl()` untested |
| `bot/sap_window.py` | 118 | Fair; `Rect` methods, `ensure_dpi_aware` untested |
| `bot/calibrate_cli.py` | 170 | Fair; offline builder tested, Win32 paths excluded |
| `bot/run_void.py` | 708 | Major gap area; dry-run integration tests exist but many internal methods untested |
| `tests/conftest.py` | 182 | Well-structured; could add more helper fixtures |
| `docs/TDD.md` | 45 | Good documentation; clear offline vs live strategy |

### Approaches

1. **Approach A: Add coverage tooling and measurement baseline**
   - Install pytest-cov, configure threshold in pytest.ini, add coverage config
   - Run `pytest --cov=bot --cov-report=term-missing` to baseline current gaps
   - Add coverage gate to CI/verify workflow
   - *Pros*: Zero behavioral change; immediate visibility; quantifiable target
   - *Cons*: Doesn't write new tests; coverage is not quality
   - *Effort*: Low (30 min to configure)

2. **Approach B: Fill VoidRunner integration gap tests**
   - Add tests for: multi-row batch completion, batch exhaustion → RE_ANCHOR_PAUSE → RE_ANCHOR_DONE, retry logic with `retries > 0`, `color_mode="skip_red_stub"` path, `go_to_list_frac` calibration fallback
   - Parameterize existing `mini_runtime` fixture for config variants
   - *Pros*: Covers the most critical untested paths; builds on existing dry-run infrastructure
   - *Cons*: VoidRunner has complex constructor (audit + factory + capture setup); testing some paths needs new fixtures
   - *Effort*: Medium (1-2 days for thorough coverage)

3. **Approach C: Add unit tests for utility/helper functions**
   - Direct tests for: `_error()`, `_stop_from_error()`, `happy_path_events()`, `png_dimensions()`, `assert_png_min_size()`, `Rect.from_dict()/as_dict()`, `load_jsonl()`, `resolve_path()`, `normalize_op()` edge cases (NaN, bool, negative), `_find_pda_column()` no-header case
   - *Pros*: Pure functions = trivial to test; high marginal coverage gain per test
   - *Cons*: Low impact individually; many small tests needed for meaningful coverage delta
   - *Effort*: Low-Medium (half-day)

4. **Approach D: Add `VoidRunner._step()` / `_capture()` / `_safe_chrome()` isolation tests**
   - Extract test harness that instantiates VoidRunner with minimal config, then calls individual methods directly
   - Verify FSM step matches expected state transitions, capture writes expected files, `_safe_chrome` delegates to driver with correct args
   - *Pros*: Tests the wiring between VoidRunner and its dependencies; higher confidence in orchestration
   - *Cons*: VoidRunner is tightly coupled to its `__init__`; needs refactoring or new factory fixture
   - *Effort*: Medium (1 day)

### Recommendation

**Start with Approach A (coverage baseline), then tackle Approach C (utility unit tests) and Approach B (VoidRunner integration gaps) in parallel.**

Rationale:
1. Coverage baseline is cheap and gives a quantitative target for subsequent work
2. Utility tests (Approach C) are pure functions with trivial setup — quick wins
3. VoidRunner gap tests (Approach B) are the highest-value integration coverage but need more setup — start early in parallel with C
4. Approach D can wait — the existing dry-run tests already exercise the wiring indirectly

### Risks

- **No risk** to production code — tests are additive, not modifying behavior
- **pytest-cov installation** may need `pip install pytest-cov` — already listed as optional in requirements.txt
- **VoidRunner complexity**: Some paths (especially re-anchor interaction) require careful mocking of `title_fn` and `rect_fn` state sequences
- **No CI**: Without a CI pipeline, coverage gates are advisory only
- **False confidence**: Coverage numbers don't guarantee test quality — some tested paths test implementation rather than behavior (e.g., `test_safe_execute.py` checks `driver.calls`)

### Ready for Proposal

**Yes** — the analysis is complete. The orchestrator can proceed to `sdd-propose` with the recommendation: start with coverage baseline, then fill utility + VoidRunner gap tests in parallel.
