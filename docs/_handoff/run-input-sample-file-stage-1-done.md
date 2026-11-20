# run-input-sample-file — Stage 1 done (T-1)

> Spec `docs/specs/run-input-sample-file.html` · R-1, R-2, R-3 · AD-1, AD-2, AD-3 · not committed.

## Files changed
| File | Change |
|---|---|
| `services/runtime/migrations/workflow_stored_templates.py` (86) | `role` column + CHECK + role-aware indexes (old ones dropped). Already registered in `migrations/_steps_platform.py` — no registry change. |
| `services/runtime/report_delivery/template_sample.py` (NEW, 104) | `ROLE_STORED`, `ROLE_SAMPLE`, `ROLES`, `check_role`, `is_stored_input`, `stored_inputs` (moved here, re-exported by `template_store`), `is_sample_input`, `sample_inputs`, `inputs_for_role`, `declared_for_role`, `declaration_problems` (pack rule). Pure. |
| `services/runtime/report_delivery/template_store.py` (499/500) | `role` kw (default `"stored"`) on `latest_in`, `latest`, `history`, `get_version`, `save_version`, `summaries`; `public_view` + audit payloads (`saved`, `downloaded`, `used`) carry `role`; `for_run` passes `role="stored"` explicitly; `read_stored` refuses a non-`stored` row. `_ref_order` wrapper inlined as `split_ref` to stay ≤ 500. |
| `services/api/routes_workflow_templates.py` (155) | `?role=stored|sample` on the 3 routes (`Literal` ⇒ 422 otherwise); `_stored_input` → `_declared_input(row, wf_id, input_name, role)`; list returns `role`. |
| `services/runtime/workforce_seed/pack_checks.py` (492) | `check_input_flags` (called by `loader._validate_workflow` = seed AND `scripts/pack_lint.py`) raises `template_sample.declaration_problems`. |
| `contracts/schemas/worker-pack.schema.json` + `contracts/generated/{python/schemas.py,rust/schemas.rs,ts/schemas.ts}` | `WorkerPackWorkflowInput.sample: boolean` (documented); regenerated (`scripts/contracts/gen.sh`). |
| Tests | `test_template_store.py`, `test_workflow_templates_routes.py`, `test_stored_data_inputs.py`, `test_fresh_db_migrate_pg.py`, `test_dwf_pack_lint.py`, `test_intent_plan.py` (fake conn keys now include role). |

## API contract (for T-2 / T-3 / T-5)
- `GET /workflows/{wf_id}/stored-templates?role=stored|sample` (`workflow.read`) ⇒
  `{workflow_id, role, inputs: [{input_name, label, required, latest: View|null, versions: View[]}]}`;
  role=sample lists the inputs declared `{"type":"file","sample":true}` (not stored).
- `POST /workflows/{wf_id}/stored-templates/{input_name}?role=…` multipart `file` (`workflow.edit` + owner/admin) ⇒ `View`. 404 not declared for that role (sample: "Quy trình {wf} không có ô dữ liệu '{input}' có file mẫu"), 403 non-owner, 422 bad type/role, 503 storage.
- `GET /workflows/{wf_id}/stored-templates/{input_name}/versions/{v}/download-url?role=…` (`workflow.read`) ⇒ `{url, filename}`.
- `View` = `{template_id, workflow_id, input_name, role, version, filename, size_bytes, uploaded_by, uploaded_at, content_sha256, header_sheets}`.
- Default role = `stored` — existing clients unchanged (besides the extra `role` keys).
- Object key of a sample: `tenants/{t}/workflow-templates/{wf}/{input}/sample/v{n}/template.xlsx|.docx`; versions numbered per (input, role).

## Tests
Offline (`--noconftest`, 9 modules): branch 155 passed / 2 failed / 34 errors vs clean HEAD 141 / 2 / 28. The 2 failures (`test_handoff_only_inputs.py` shipped-pack counts) are red on HEAD too. Every error is a missing `pg_store` / `pg_conn` fixture (PG lane). +14 offline tests pass; +6 PG tests written, **not run** (no `AGENTOPS_TEST_PG_URL` / EKS here) — run with `bash scripts/test-eks.sh services/tests/test_template_store.py services/tests/test_workflow_templates_routes.py services/tests/test_stored_data_inputs.py services/tests/test_fresh_db_migrate_pg.py`.

## Gates
`lint-guardrails.sh` PASS (0 errors; only warning on touched files is pre-existing line 30 of `test_fresh_db_migrate_pg.py`) · ruff 0.17.4 clean · `scripts/contracts/check.sh` OK (run against a temporary index, so the real index is untouched) · `secret-scan.sh` CLEAN · no new deps.
