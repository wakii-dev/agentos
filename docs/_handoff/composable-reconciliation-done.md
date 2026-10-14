# Composable Reconciliation (teams/new) — DONE

> Branch `harden/uc10-succeed` → MR #261 → `ci`. Built from the plan
> `docs/plans/teams-new-composable-doisoat-2026-06-20.html`; SDD
> `docs/design/teams-new-composable-reconciliation.html`.

## Outcome
A user describes a BI↔CQT reconciliation in teams/new → the platform composes a chain of
**EXISTING generic base ops** (merge → transform → derive_column → aggregate → reconcile →
derive_column → transform → report) → runs → produces the CORRECT result (golden **10108
matched / 1 lệch**, the BI-only invoice 1856022568) — or **fails loud** if wrong. **No new
bespoke op, no hand-built team, no workaround.** `services/domain/tax_reconciliation` (the v2
TaxReconciler) is the golden MEASURE only — UNTOUCHED. `services/runtime/operations/*`
UNTOUCHED (git-verified).

## Verified BY COMMAND (evidence)
- **Chain → 10108/1** via the REAL interpreter on REAL FAF001 (`test_composable_reconciliation_chain.py`).
- **Extractor composes == builder**, only generic kinds; **golden-gate fail-loud** (wrong tolerance → match_pct≪100, gate NOT satisfied) (`test_composable_reconciliation_extractor.py`).
- **Live confirm bridge → dry-run 10108/1** through the real API endpoints (`test_confirm_bridge_composes_reconciliation_then_dry_run_10108_1`).
- **RC-6**: taught recording replays in the Mode-B trial (executed, not simulated); fail-loud when unbound (`test_rc6_recording_bind_trial.py`).
- **Tier-2 by config**: `build_reconciliation_spec(column_map=CASH_EWALLET_COLUMN_MAP)` validates + identical generic op-kind sequence.
- **Column-gate fix**: derived/produced columns no longer trip COLUMN_NOT_IN_SAMPLE; a genuine absent SOURCE column still fails loud (regression tests in `test_intake_column_check.py`).
- **Durable publish-gate**: a fetch-less reconciliation whose dry-run is GREEN can activate (signature-honored across re-confirm/propose) (`test_intake_dry_run_gate.py`).
- **REAL-UI Playwright (deployed kind, real browser, finance.lead)** — `uc10-faf001.reconciliation-composable.create-run.spec.ts`, **5 passed**: confirm composed the chain (reconcile op, generic kinds), dry-run golden **match_pct=100 / matched=1 / total_actual=1** (UI panel data-match=100), and **activate succeeded 409→200** (gate fix proven). Run-to-terminal left best-effort (pre-existing run-form file-binding E2E limit, same as the canonical uc10 spec).
- **FE**: vitest 35 passed (preset 9 + OpChainEditor 26), tsc clean, token net-zero.
- Senior review (W4): **APPROVED, 0 P0/P1, scope 100%**. Security scan (W5): **no [BLOCK]**; real-data screenshots (`e2e/artifacts/`) + data files (`docs/requirements/af/**`) confirmed gitignored (not committed).

## Steering: English naming
All file/identifier/variable names are standard industry English (`reconciliation`/`reconcile`).
Vietnamese kept ONLY for the data-contract output columns (DS_HD_Lech 19 cols) + real source
headers + UI copy (i18n) + the intent-recognition regex (matches the BA's VN description = data).

## Key files
- Backend: `services/runtime/ai/reconciliation_chain.py` (builder), `reconciliation_extractor.py` (seam), `intake_column_thread.py` (gate threading); `services/api/_intake_reconciliation_bridge.py` (confirm bridge), `_teams_trial_binding.py` (RC-6); MOD `routes_intake.py`, `routes_teams.py`, `_intake_golden.py`, `_intake_definition.py`, `_intake_dry_run.py(+_read)`, `_intake_activate_bridge.py`, `runtime/ai/intake_column_check.py`.
- FE: `services/ui/src/lib/reconciliationPreset.ts`, `pages-next/teamCreation/ReconciliationPreset.tsx`, `OpChainEditor.tsx (+4)`, i18n.
- Tests: 3 new reconciliation/RC-6 PG tests + the real-UI spec; regression added to column-check/dry-run-gate/routes-intake.

## Known follow-ups (documented, non-blocking)
- Arbitrary CQT upload filenames: the chain declares `cqt_0..5`; the real UI proof uploads normalized names. A `file[]` "cqt" slot (like v2's `cqt_files`) would bind arbitrary names generically — future ergonomics.
- Run-form file-binding E2E limit (pre-existing) blocks the automated run-to-terminal; activate is proven.
- `routes_teams.py` 1390 LOC — pre-existing debt, flagged (not refactored in this scope).
- Confirm bridge keys on goal text (over-eager); the golden-gate + column-gate keep it fail-loud. Reading explicit user column intent is a future extractor iteration.
