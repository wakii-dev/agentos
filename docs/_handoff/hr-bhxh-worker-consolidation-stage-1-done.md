# hr-bhxh-worker-consolidation — Stage 1 done (generic capabilities) · #1775

## Delivered (code + tests written; PG pytest NOT yet run)
- A1 T-1 R-6: overlay `pack.worker.{display_name,description,org_unit}`, `workflows.<id>.tenants`,
  `include_workflows` → `packs/authoring/fragments/<name>.json`
  (`scripts/_pack_from_template_finish.py`, new `scripts/_pack_from_template_include.py`, tests in `test_s1d_finish.py`).
- A2 T-2 R-7: `worker.org_unit` → `workers.org_unit_id` per tenant (`writers.py`, `pack_checks.py`,
  `contracts/schemas/worker-pack.schema.json` + regenerated `contracts/generated/*`), test `test_pack_worker_org_unit.py`.
  ⚠ Tests that install hr-h6 must call `org_seed.seed_organisation(pg_store)` first once the pack declares org_unit.
- A3 T-3 R-8: new `pack_retire.py`; loader archives stale shared workflow instances; manifest `retired`
  ({pack_id: {worker_id, successor}}) archives old worker + copies members (`pack_sync.py`, `loader.py`,
  `test_pack_sync_plan.py`, new `test_pack_sync_retire.py`). Gap: hand-made schedules (non `trg_`) not removed → open tech-debt issue.
- A4 T-4 R-9: `definition.form.columns` (1|2) — `services/runtime/specs/run_form.py`, `_v2_shapes.py` (GET /v2/workflows/{id}
  returns `form`), loader validates at install (orchestrator added 1 line), FE `WorkflowRun.tsx` grid + helpers + tests.
- A5 T-5 R-10: `GET /workflows/{wf_id}/stored-templates/{input_name}/versions/{version}/download-url` → `{url, filename}`;
  preview/download generalised to a `PreviewSource` (`lib/artifactPreview/source.ts`), new `StoredTemplateActions.tsx`,
  icons in `RunFileField` + `StoredTemplateManager`; audit `workflow_template.downloaded`.

## Gates verified by orchestrator (2026-11-03)
- ruff 0.16.0 `services/ scripts/`: 15 errors, all pre-existing (identical on origin/ci baseline), none in branch files.
- imports OK; `lint-guardrails.sh` PASSED WITH WARNINGS (no failure).
- `npm run check:fe` OK; `npm run test` 257 files / 2323 tests passed.
- `make contracts-check`: NOT verified — rustfmt missing on this machine.

## Blocker / next
- This machine has no EKS access (no kubeconfig/aws CLI). B chose: push branch + GitLab pipeline `RUN_CI=true`
  (be-checks runs PG pytest) + Jenkins build_ci → ci-agentos.frt.vn for E2E. Push requires asking B first.
- Next: Stage 2 (T-6 data: fragments for 12a/12b, authoring hr-h6 name/org_unit/tenants long_chau for 12/12a/12b,
  `form.columns: 2`, --finish, delete hr-bhxh-decrease.json, manifest retired, fix pack tests incl. org seed),
  then T-7 docs, T-8 E2E, T-9 review/scan/commit.
