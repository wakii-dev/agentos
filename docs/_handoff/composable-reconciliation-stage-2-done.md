# Composable Reconciliation — Stage 2 DONE (Compose + ergonomics)

> Branch `harden/uc10-succeed`. PG-only. NOT committed (commit after senior review + security scan).
> Verified BY COMMAND (orchestrator): 249 passed across renamed tests + broad intake regression on PG; FE 35 vitest.
> NAMING: all new file/identifier/variable names are standard English (reconciliation/reconcile) per steering. Vietnamese kept ONLY for the data-contract output columns + UI copy + intent-recognition regex (matched input).

## Exit-gate verdict: PASS (all by command)
- [x] Extractor composes the chain: `compose_reconciliation_spec(desc)` uses ONLY {merge,transform,derive_column,aggregate,reconcile,report} AND `== build_reconciliation_spec(...)` (deterministic builder; no new op).
- [x] R-10 golden-gate fail-loud: dry-run on REAL FAF001 vs DS_HD_Lech → match_pct=100 (10108/1, invoice 1856022568), publish_gate_satisfied_via="intake_dry_run"; wrong param (tolerance=0) → match_pct≪100 + extra>0 + gate NOT satisfied (no silent-wrong).
- [x] Tier-2: `build_reconciliation_spec(column_map=CASH_EWALLET_COLUMN_MAP)` validates + only generic kinds; identical op-kind sequence to tier-1 (reuse by config).
- [x] FE "reconciliation" preset in OpChainEditor (config-driven), vitest 35 passed; tsc/eslint clean; token net-zero.
- [x] Intake regression green on PG (249 passed incl. test_intake_extractor/dry_run_gate/routes_intake/builder/mapper).

## W-D — extractor + golden-gate (backend)
- NEW `services/runtime/ai/reconciliation_extractor.py` (261): the seam `is_reconciliation_intent` → `extract_reconciliation_params` → `compose_reconciliation_spec` → `build_reconciliation_definition`. Imports `build_reconciliation_spec` (does NOT re-author chain). Presets: `bi_cqt` (tier-1) + `cash_ewallet` (tier-2, English example headers). Intent regex contains Vietnamese tokens (matches the BA's VN description — input data, not a name).
- MOD `services/api/_intake_golden.py` (+10/−1): `_norm_cell` empty-string≡NaN (fixed false-FAIL).
- MOD `services/api/_intake_definition.py` (+29): golden is a blocking acceptance gate for the publish bridge when an `expected` is supplied (`_golden_diff_passes`) — fixed silent-wrong.
- NEW `services/tests/test_composable_reconciliation_extractor.py` (317): exit gates 1/2/3.

## W-B — FE composable preset
- NEW `services/ui/src/lib/reconciliationPreset.ts` (301): pure `buildReconciliationOps(config)` → 8 ordered IntakeTransform[]; `ReconciliationConfig`, `RECONCILIATION_BI_ROLES/CQT_ROLES`, `RECONCILIATION_OUTPUT_COLUMNS` mirror `reconciliation_chain.py` (English canonical names + role keys).
- NEW `services/ui/src/pages-next/teamCreation/ReconciliationPreset.tsx` (218): toggle + inline config form; "Áp dụng" → commitOps (round-trips /intake/confirm).
- MOD `OpChainEditor.tsx` (+4): render `<ReconciliationPreset onInsert={commitOps}/>`.
- MOD `i18n/{en,vi}.json` (+9 each): keys `team_creation.intake.reconciliation.*` (VN message values kept).
- NEW `services/ui/src/__tests__/reconciliationPreset.test.tsx` (225): 9 tests (kind order, editable fields, 2nd reconciliation by config).
- Boundary: FE `IntakeTransform.op` == interpreter `kind`; reconcile emits `params.left/right` (backend reads `left_ref||left`); merge `params.input_ref:string[]`. Traced 1 value E2E (COL_KYHIEU → rename map on /intake/confirm body).

## SDD
`docs/design/teams-new-composable-reconciliation.html` — Stage-1 W-A + W-C, Stage-2 W-D + W-B all complete (op-chain table uses English intermediate names; naming note added).

## For Stage 3 (real-UI)
- Deploy api+ui (`./scripts/deploy-fast.sh --helm api ui` + rollout-restart for `:dev`).
- Playwright (finance.lead/demo, real browser) /teams/new → describe reconciliation → upload FAF001 (+ teach fetch if proposed; RC-6 replays) → dry-run GREEN matching golden → activate → run → verify = 10108/1 (or blocked@approval w/ correct DS_HD_Lech). Tier-2: a SECOND reconciliation via the preset/config.
- NOTE: the extractor (`reconciliation_extractor`) is a standalone composer the dry-run path can use; check whether teams/new's live intake auto-routes a reconciliation description to it, or whether the FE preset is the compose entry on the UI. Wire/verify the UI entry point in Stage 3 if the real-UI flow needs it.
- Then senior review (W4) + security scan (W5) + commit + push MR #261→ci.
