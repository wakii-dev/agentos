# Stage 0 done — Cleanup (gỡ hardcode CQT, giữ generic)

> Branch `harden/uc10-succeed`, MR #261 → ci. Reads next: Stage 1.

## Removed (per-case hardcode)
- `services/runtime/ai/reconciliation_chain.py` (358 LOC) — `build_reconciliation_spec`, `DEFAULT_COLUMN_MAP`.
- `services/runtime/ai/reconciliation_extractor.py` (261 LOC) — `is_reconciliation_intent`, `build_reconciliation_definition`.
- `services/api/_intake_reconciliation_bridge.py` (128 LOC) — `maybe_reconciliation_definition` + its wiring in `routes_intake.confirm_intake` (now plain `build_from_mapped`).
- FE: `lib/reconciliationPreset.ts`, `pages-next/teamCreation/ReconciliationPreset.tsx`, import+`<ReconciliationPreset>` block in `OpChainEditor.tsx`, 9 i18n keys `team_creation.intake.reconciliation.*` (en+vi).
- Dedicated tests: `test_composable_reconciliation_chain.py`, `test_composable_reconciliation_extractor.py`, `reconciliationPreset.test.tsx`, `uc10-faf001.reconciliation-composable.create-run.spec.ts`; + 2 hardcode-dependent funcs in `test_intake_column_check.py` (`_reconciliation_known_header`, `test_composed_reconciliation_*`).

## Kept (generic — DO NOT re-remove)
- golden-gate `_intake_golden`/`_intake_definition`; RC-6 `_teams_trial_binding`; row-cap dry-run; column-gate `intake_column_check` (+ generic `test_reconcile_fanout_threads_left_right_match`); form Đặc tả `agentOpAdapter`/`OpChainPickers` reconcile-picker; `build_from_mapped`.

## Confirmed: confirm path is now generic-only
`POST /intake/confirm` -> `_ground_columns` -> `build_from_mapped(intake, mapped)` -> contract gate -> persist + activate-blobs. No per-case interception. A reconciliation reaches its golden by the user editing the auto-proposed team via the Đặc tả form, then dry-run -> golden-gate.

## Exit gate — all PASS (verified by command)
- PY composition symbols (excl tests) = 0; FE preset refs = 0; no deleted-module imports anywhere.
- PG suite (5 intake files) = **181 passed**.
- FE `tsc --noEmit` clean; vitest `OpChainEditor`+`agentOpAdapter` = **85 passed**.

## Generic tier to fix next (Stage 1 investigates, Stage 2 patches)
- `services/runtime/ai/team_composer.py` (293) + `team_composer_mock.py` (432) — decompose UC -> personas/archetypes/edges.
- `services/runtime/ai/operation_synthesizer.py` (422) — per-agent ops by archetype (mock emits placeholder reconcile `key=["id"],compare=["amount"]`).
- `services/runtime/ai/spec_workflow.py` (867) — wire DAG.
- SoT shape reference: `services/runtime/ai/builtin_usecase1_team.py` (455).

## PG access
`tmp/.test_pg_url` populated; pf 5433 -> cluster PG. Run: `AGENTOPS_TEST_PG_URL="$(cat tmp/.test_pg_url)" .venv/bin/python -m pytest <file> -p no:cacheprovider -o addopts='' -q`.
