# generic-autobuild DONE — Stage 4 + overall

> Branch `harden/uc10-succeed`, MR #261 → ci (pushed `6586ca9..8bd4986`, 5 commits).

## Outcome
Removed the per-case CQT reconciliation hardcode and made the GENERIC team-autobuild tier
produce the correct multi-source reconciliation team. CQT 10108/1 is a test case only.

## Commits (on base 6586ca9)
- `6c1c768` Stage 0 — remove per-case hardcode (chain/extractor/bridge + FE preset + 9 i18n + 4 dedicated tests); unwire confirm bridge → plain build_from_mapped.
- `255ccc6` Stage 1 — `test_generic_autobuild_reconciliation.py`: generic chain builds a 9-persona DAG for CQT + e-wallet (tier-2 generality).
- `f0b7fec` Stage 2 — operation_synthesizer reconcile key/compare derived from class-generic NL hints (no if-CQT).
- `02b95bf` Stage 3 — agentOpAdapter: reconcile op is picker-editable (key_normalize round-trips) + AgentOpChainView.test.tsx.
- `8bd4986` Stage 4 — senior review doc-hygiene patches + SDD.

## Verification (cited)
- PG (after review): **170 passed** — test_generic_autobuild_reconciliation + test_operation_synthesizer + test_intake_column_check + test_routes_intake.
- FE: `tsc --noEmit` clean; **vitest 104 passed** (AgentOpChainView + agentOpAdapter + agentOpAdapter.reconcile + AgentSpecForm + AgentIOFlow).
- Real-UI E2E (deployed kind, real LLM, finance.lead): `uc10-faf001.create-run` **5 passed (1.6m)** — teams/new → analyze → intake op-chain editor → 7 real FAF001 files → dry-run EXECUTED → terminal A (teach-gate), NO BREAKS, RC column-resolution held. Proves Stage 0 confirm-path change did not regress the real-UI flow.
- Conformance §3 gate: precise composition-hardcode grep = 0; reconcile derivation class-generic (CQT→số hóa đơn, e-wallet→mã giao dịch, no-hint→id/amount).
- Senior review: APPROVED (0 P0/P1/P2, conformance YES, boundary shape sound). Security scan: CLEAN (0 BLOCK/WARN).

## Honest boundary — the "dry-run = 10108/1" goal
On the real UI the journey reaches **terminal A (teach-gate)**: the LLM models BI as a portal
fetch needing a taught browser recording — an OPERATIONAL prerequisite (needs a real captured
BI portal session), not a code gap. Reaching exact 10108/1 must NOT be forced by code: the
golden is the seeded domain `TaxReconciler` output, and special-casing CQT to reproduce it is
the exact per-case hardcode this task removed (architecture-conformance.md §3/§4 BLOCK —
"a green feature on a hardcoded architecture is a defect, not done"). The golden-gate fail-loud
is the correct architectural terminal; the user closes the gap by editing the auto-proposed
team via the Đặc tả form (now incl. the reconcile op — Stage 3) + teaching the fetch.

What IS proven (no hardcode): (1) generic auto-build builds the correct team (Stage 1, CQT+e-wallet);
(2) the Đặc tả lets the user edit the reconcile key/compare/tolerance (Stage 3); (3) the real-UI
generic flow runs end-to-end with no regression (Stage 4).

## Pre-existing items (KEPT per plan, untouched — not new hardcode)
- Golden-measure builtin tax pipeline: `services/runtime/activities/tax.py` (reconcile_bi_cqt/detect_anomalies), `preview.transform_cqt_files`, `live_fetch.fetch_cqt_sources`, CQT URL config, `templates/finance.tax_reconciliation.v2.json`.
- `team_composer_mock._portal_session_source` (cqt/bi/bravo portal-name → session-id map, generic fallback).
- Pre-existing seed warning: agent "Agent Fetch Report" fails the persona-naming rule → falls back to hardcode roster (gracefully). Unrelated to this task.

## Environment restored
Port-forward stopped; tmp/.test_pg_url + tmp/pf.log removed. Dev cluster runs the deployed
api+ui with these changes (intended). No AGENTOPS_DEV_AUTH toggled (real Keycloak storageState used).
