# debt-2026-10-28 — intake-activate-validation — done

Branch `fix/intake-activate-validation` (off `origin/ci`), worktree `tmp/wt-intake-activate-validation`.
Harness layer: **Validation** (deterministic, no LLM/prompt change). Nothing committed.

## TD-0205 (rest) — activate runs no join-key-uniqueness check when the publish gate is OFF

**Verdict:** fixed (code + PG tests); kind/real-app proof still pending.

**Root cause:** `services/api/routes_teams_activate.py:195` only consults trial/dry-run verdicts
inside `if _publish_gate_enabled(tenant_id)` (`_teams_gates.py:39-51`, default OFF). The only
uniqueness check lived in the dry-run lanes (`_intake_dry_run.py:181`,
`_intake_dry_run_persisted.py:34`). With the gate OFF, `/activate` therefore never checked the
data, and a cartesian (duplicate-key) chain could be published.

**Fix:** new `services/api/_intake_activate_sample_gate.py::sample_data_contract_issues(sess,
tenant_id, session_id, definition)`. It re-reads the session's **durable** sample manifest
(`load_persisted_samples(phase="dry_run", row_cap=dry_run_row_cap(spec))` +
`bind_persisted_samples(bundle, contract_definition)`, the same path the persisted dry-run uses)
and runs the existing `non_unique_join_keys` / `non_unique_join_key_issues`. It returns
contract-shaped issues. They feed the **always-on contract gate**: the codes `JOIN_KEY_NOT_UNIQUE`,
`DERIVE_TEXT_ARITHMETIC` and `SOURCE_SAMPLE_UNVERIFIED` were added to
`_teams_contract._HARD_CONTRACT_CODES`. The result is the existing 422
`WORKFLOW_CONTRACT_INVALID` problem+json, with one `errors[]` entry per issue. No new flag.

- The check is wired into **both** `activate` and the read-only `/validate` checklist, so the two
  stay in lockstep. It runs off the event loop (`asyncio.to_thread`).
- It does **not** run inside `_contract_issues_for_session`, so trial and chat-feedback callers
  don't read samples on every call.
- It is skipped when the session has no `source_samples` manifest (`NEEDS_SAMPLE_PREFLIGHT` owns
  that case) or when the chain has no join or derive (nothing to judge, so no I/O).
- Fail-closed: if a manifest exists but can't be re-read or bound to the chain being activated,
  you get `SOURCE_SAMPLE_UNVERIFIED`, naming the source and code. To resolve, re-upload the
  sample.

## TD-0207 — derive arithmetic reliability rested on the LLM emitting `number`

**Verdict:** fixed (refuse-loud, not auto-cast); kind/real-app proof still pending.

**Root cause:** `services/runtime/operations/derive_column.py` (per-row path) and
`transform.py:337-356` evaluate raw cells. The `num()` wrapper and the `_vec` coercion are only
emitted for the *structured* derive builder
(`_intake_build_transforms._compose_derive_expr`). A free-expression derive
(`col['Thu'] - col['Chi']`), or one placed after a `normalize` (which always returns strings),
dies mid-chain on a text amount unless the extractor emitted `ops:['number']`.

**Fix:** new pure module `services/api/_intake_derive_operand_types.py`.
`text_arithmetic_derives(definition, frames)` seeds column kinds from the **real** sample frames,
then walks the built ops in order and updates the kinds:

- `cast` → number or text
- `normalize` → text
- `rename` → moves the kind to the new name
- a join → adds `_x` / `_y` suffixed names
- a derive's output → unknown (or number for the `_vec` path)

It flags a direct column operand of `- * / // % **` or unary minus. For `+`, it flags only when
the other side is numeric, so text concat stays legal. Operands wrapped in `num()` (or any call)
are not flagged. Unknown kinds never refuse.

`text_arithmetic_issues` builds a VI message that names the step, the column and the fix (a
"chuyển về dạng số" step, or `num(col['…'])`). It never quotes a cell value. The check is wired
before the chain runs in:

- `_intake_full_validate.full_validate`
- both dry-run lanes (`dry_run_for_session`, `dry_run_persisted_samples`): return
  `{ok: False, issues, text_arithmetic}`
- activate / `/validate` (via the module above)

Design call (the ledger said to agree it with the reviewer): **refuse + name the fix**, not
auto-insert a `cast`. Auto-casting would mean renumbering the positional `T{i}` refs (the same
risk `_intake_join_uniqueness` already declines) and silently changing the user's chain.

## Files

| File | Change |
|---|---|
| `services/api/_intake_derive_operand_types.py` | **new**, 200 LOC (pure) |
| `services/api/_intake_activate_sample_gate.py` | **new**, 92 LOC |
| `services/api/routes_teams_activate.py` | +7 (392 / 400 budget) |
| `services/api/_teams_contract.py` | +2 hard codes (473 / 500) |
| `services/api/_intake_dry_run.py` | +8 (414 / 500) |
| `services/api/_intake_dry_run_persisted.py` | +5 (59) |
| `services/runtime/ai/_intake_full_validate.py` | +11 (312 / 500) |
| `services/tests/test_intake_activate_sample_gate.py` | **new**, 5 tests (144) |
| `services/tests/test_intake_derive_text_arithmetic.py` | **new**, 8 tests (172) |

- Ruff is clean on all 9 files.
- No env reads.
- `_column_ref` (private) is reused from `services/runtime/operations/_derive_dates.py` rather than
  duplicated.

## Tests (PG :5434, with lock)

- New: **13 passed**.
- Neighbouring suites: **114 passed, 2 skipped** (activate, full_validate, v2 full_validate,
  dry-run gate / persisted / route / autobind, join uniqueness, teach, rec-fin question gate,
  v2 owner) and **383 passed, 5 skipped** (builder, contract feedback, column gates, routes_intake,
  routes_teams, trial readiness, source binding, unified flow, page-read-plan, …). No new failures.

Red-when-reverted (each revert run, then restored, then green again at 13/13):

| Revert | Failing test(s) |
|---|---|
| R1: drop the `sample_data_contract_issues` call in `activate` | `test_activate_refuses_duplicate_join_key_with_publish_gate_off` |
| R2: drop the 3 codes from `_HARD_CONTRACT_CODES` | that test plus `test_validate_checklist_shows_the_same_blocking_issue` |
| R3: drop the refusal in `full_validate` | `test_full_validate_refuses_before_running_the_chain` |
| R4: drop the refusal in the persisted dry-run | `test_persisted_dry_run_refuses_before_running_the_chain` |
| R5: drop the refusal in the upload dry-run | `test_upload_dry_run_refuses_before_running_the_chain` |

## Still needs kind / real-app proof

1. Real reconciliation session on kind (bank statement + Bravo with duplicate `BankTransactionId`):
   - with the publish gate OFF, `/activate` → 422 `JOIN_KEY_NOT_UNIQUE`
   - after adding the Gộp step → activates
2. Run `make e2e-local-quick` (teach_byot / golden2 lanes). That confirms the new
   `SOURCE_SAMPLE_UNVERIFIED` fail-closed path does not block existing activations whose
   persisted samples bind cleanly. The route test monkeypatches `_contract_issues_for_session`
   and the sample loader, so binding against a real `contract_definition` is not proven by unit
   tests.
3. FE: the readiness checklist renders the three new codes as generic blocking rows. No UI
   change was made.

## Proposed ledger text

- **TD-0205** → `Done (fix/intake-activate-validation: _intake_activate_sample_gate + JOIN_KEY_NOT_UNIQUE hard code at activate//validate, always on; test_intake_activate_sample_gate 5/5, red-when-reverted R1/R2; kind E2E pending)`. Part (2), refusal resets the green, was already done in `_intake_routes_dry_run.py`.
- **TD-0207** → `Done (fix/intake-activate-validation: _intake_derive_operand_types refuse-loud before chain in full_validate + both dry-run lanes + activate; test_intake_derive_text_arithmetic 8/8, red-when-reverted R3–R5; kind E2E pending)`.
- **New P3, Open:** legacy sessions with only `sample_columns.row_sample` (no durable
  `source_samples` manifest) are not checked at activate. Fix: re-upload, or check the row
  samples.
- **New P3, Open:** type tracking uses one column namespace across branches (join suffixes are
  approximated as pandas `_x` / `_y`). An unknown kind never refuses, so the only risk is a
  missed check, never a false block.
