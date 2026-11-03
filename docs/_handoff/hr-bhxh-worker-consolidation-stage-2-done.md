# hr-bhxh-worker-consolidation — Stage 2 done (data + docs) · #1775

## Delivered (not committed; PG pytest NOT run — no EKS access from this machine)
- Data: fragments `packs/authoring/fragments/wf_hr_bhxh_decrease{,_maternity}.json` (form.columns 2, tenants long_chau,
  versions 2.4.0 / 1.1.0); authoring hr-h6 (name "An Xử Lý BHXH", org_unit hr-operations, wf_hr_12 long_chau,
  include_workflows, pack 1.1.0); finished `hr-h6-social-insurance.json` (offline finish, 2 runs identical);
  `hr-bhxh-decrease.json` deleted (staged); manifest `retired: {hr-bhxh-decrease: {wk_hr_bhxh_decrease → hr-h6-social-insurance}}`.
- Orchestrator fix: `pack_retire.hand_over_tables` (successor takes over the retired pack's tables it declares, run at the
  start of the sync pass) — without it hr-h6 1.1.0 install is refused wherever hr-bhxh-decrease ran (pack_tables owner rule).
  Tests: `test_pack_sync_retire.py` (+2).
- Tests: hr-h6 / 12a / 12b pack tests point at hr-h6; PG fixtures seed org tree; new `test_hr_bhxh_worker_consolidation.py`
  (consolidation from old state + install/publish moved here to keep `test_hr_bhxh_decrease_pack.py` ≤ 800 LOC);
  fixture `services/tests/fixtures/retired_packs/` (old pack from HEAD).
- Docs (A7): user guide VN/EN, test guide, ci-factory runbook, RAI record 2.0-draft (UNSIGNED), mcp docs, Changelog hr-12.

## Verified (2026-11-03)
- instance_view: fptshop → wf_hr_08 only; long_chau → 08, 12, 12a, 12b; worker wk_hr_h6.<tenant> "An Xử Lý BHXH", hr-operations; form 2 cols on 12a/12b.
- manifest_problems = []; offline finish: only pre-existing ams-w1/ams-w6 drift (#1788).
- ruff 0.16.0 clean on changed .py; all changed .py within size budget; lint-guardrails 331 warnings = baseline 331;
  secret-scan BLOCK=0 WARN=0; check:fe OK; vitest all green.
- Pre-existing reds proven on origin/ci: ams-w1/w6 drift (#1788), mcp-tool-contracts.html stale in 6 sections, same on branch (#1791).
- Expected red until A signs RAI for 1.1.0: pack_lint `[rai]` → test_s2_h6_pack lints_clean, test_s2c_tenant_scope lint test.

## PG tests to run on CI
`-k "hr_bhxh or s2_h6 or s2c_tenant_scope or s1d_finish or pack_sync or worker_org_unit or run_form or workflow_templates or intent_router_golden or wf_readiness or gov_rai"`

## Next
Ask B: push branch + RUN_CI pipeline (+ baseline pipeline on ci), A signs RAI 1.1.0, Jenkins build_ci → E2E (T-8);
check fptshop HR-12/12a hand-made schedules (#1787); senior review (G8) → scan → B tests → commit.
