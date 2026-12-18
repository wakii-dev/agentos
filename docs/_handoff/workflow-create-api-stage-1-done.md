# workflow-create-api — Stage 1 done (backend: T-0, T-2, T-3, T-7)

> Spec `docs/specs/workflow-create-api.html` · GitLab #3182 · branch `feat/3182-workflow-create-api`
> (base `origin/ci` 5fbeb4edc) · not committed, not pushed (G4.2).

## T-0 — reproduction on `origin/ci` code (ROOT R)

PG test run on dev EKS (ad-hoc pod, ns `agentos-test`, context `eks-agentos-dev`) against a
pristine `git archive origin/ci` tree. A draft workflow (`status='draft'`) is pinned with
`ensure_pin` (snapshot row), its live definition is then changed, and `POST /runs` is called
with the snapshot's `workflow_version_id` (durable lane, fake Temporal client). Output verbatim:

```
T0 versions: [{'id': 'wfv_7e8785f87e644183', 'version': '1.0.0+snapshot.1329d989c897', 'published_by': 'system:snapshot'}]
T0 draft pin: wfv_7e8785f87e644183 1.0.0+snapshot.1329d989c897 marker system:snapshot
T0 POST /runs as finance.lead: 200 body={"run_id":"run_25c15269e8774e09","workflow_version_id":"wfv_7e8785f87e644183"} runs.workflow_version_id=wfv_7e8785f87e644183
T0 POST /runs as finance.approver: 403 body={"type":"/problems/permission-denied",...,"detail":"thiếu quyền khởi chạy (runs.trigger)",...} runs.workflow_version_id=None
T0 POST /runs as builder.finance: 403 body={"type":"/problems/permission-denied",...,"detail":"thiếu quyền khởi chạy (runs.trigger)",...} runs.workflow_version_id=None
T0 pinned definition marker: draft-a
======================== 1 passed, 1 warning in 11.95s =========================
```

Conclusion: a never-published workflow runs pinned to an explicit snapshot version, and the
worker loads the pinned definition (`draft-a`), not the live one. The only refusals are the
existing `runs.trigger` / assignment gate: there was **no owner gate** for a draft ⇒ R-8 needed
code (done, see below).

## Files changed (LOC = file size after; +/- = diff vs origin/ci)

| File | LOC | +/- | What |
|---|---|---|---|
| `services/api/_workflows_source_create.py` (new) | 421 | new | `POST /workflows/source-creates` (T-3) |
| `services/api/_workflows_source_publish.py` (new) | 382 | new | draft helpers + `publish_source_draft` (T-7, R-10) |
| `services/tests/test_workflow_source_create_pg.py` (new) | 488 | new | 15 tests / 20 cases |
| `services/runtime/workforce_seed/workflow_source.py` | 306 | +121/-6 | `SOURCE_PACK_KEY` in `FROZEN_KEYS`; `source_pack_view`, `locate_source_pack`, `source_entry`, `shipped_by_a_pack`, `_stored_source`; `find_source` skips snapshot rows (T-2) |
| `services/runtime/workflow_versions/store.py` | 409 | +48/-3 | `next_published_version`, `insert_draft_version`, `is_draft_version`; `_snapshot_pin(changelog=…)` |
| `services/runtime/workflow_versions/__init__.py` | — | +6 | exports |
| `services/runtime/workforce_seed/workflow_seed.py` | 194 | +21 | seed skips a row carrying `_source_pack` before any write |
| `services/api/_workflows_source_edit.py` | 343 | +55/-14 | `publish` flag (default `true`), drafts, unpublished source workflows |
| `services/api/_workflows_publish.py` | 157 | +15 | query `version_id`, `force`, `reason`; hand-over branch |
| `services/api/_run_start_flow.py` | 273 | +29 | R-8 owner gate (`assert_may_run_source_draft`) |
| `services/api/routes_workflows.py` | 449 (ceiling 532) | +2 | `include_router` |

Ruff (`uvx ruff check --line-length 100`) clean on every changed file; `ruff format` applied to
the three new files only (the existing modules are not ruff-format clean on `origin/ci`, so
formatting them would be a drive-by). `scripts/error_contract_inventory.py --check-baseline`
passes. No env reads, SQL parameterized.

## API contract (for Stage 2: contracts + allowlist)

### `POST /workflows/source-creates`
Permissions: `workflow.edit` + `workflow.publish`; `workflow.publish_wide` for a visibility in
`department|tenant|ho` **or** any compiled step whose skill type is L3+
(`delegation_hint.requires_human_approval`; MCP write ⇒ `action`, MCP read ⇒ `fetch`, other
steps ⇒ their `type`, unknown ⇒ L3+). Caller must own / manage the pack worker (or be an
`owner` assignee, or admin). Tenant = caller's chain (fail-closed).

Request (`extra="forbid"`):
```json
{"pack_id": "dwf-lib-demo", "workflow_id": "wf_leave_check", "name": "Kiểm phép",
 "description": "…", "worker_id": null, "visibility": "personal",
 "definition": {"steps": [{"id": "check_balance", "skill_ref": {"skill_id": "…", "version": "1.0.0"}, "params": {…}}, …]},
 "changelog": "", "dry_run": false, "publish": false}
```
`workflow_id` pattern `^[a-z][a-z0-9_]{2,79}$`; stored as `<id>.<tenant>` on a shared pack
(`pack_v2.instance_id`). `definition` must not carry `_source_pack`, `triggers`,
`mcp_server_strategies`, `_authorization_grants`, an embedded `skill_spec`, `${tenant.*}`,
`${deploy.*}`; `definition.workflow_id` only if equal to the stored id.

Response 200 (draft — default):
```json
{"workflow_id": "wf_leave_check", "pack_id": "dwf-lib-demo", "worker_id": "wk_dwf_lib_demo",
 "visibility": "personal", "version": "1.0.0+snapshot.90735e5adcb8", "tables": [],
 "steps": ["check_balance", "manager_approval", "create_ticket"],
 "approval_required_steps": ["create_ticket"], "credentials_missing": [],
 "status": "draft", "version_id": "wfv_074c286622ad4b37", "definition_hash": "90735e5a…"}
```
`dry_run: true` ⇒ same keys minus `version_id`, `status: "dry_run"`, `version: "1.0.0"`
(everything is written then rolled back). `publish: true` ⇒ `status: "published"`,
`version: "1.0.0"`. Errors: 409 id taken (DB or any pack file of the image, the detail names the
pack) / publish gate refused; 422 source fails a pack check (detail names the step), unknown
`pack_id`, wrong `worker_id`, bad `visibility`, server-owned key; 403 worker / visibility / L3+.
Audit `workflow.created_from_source` `{workflow_id, pack_id, worker_id, visibility, version_id,
version, published, approval_required_steps}`.

### `POST /workflows/{id}/source-edits` — new field `publish: bool = true`
`true` = today's behaviour byte-for-byte. `false` ⇒ writes a draft (snapshot row with
`source_json` + `skill_refs`), nothing that runs changes; response = today's summary +
`{"status": "draft", "version": "2.1.0+snapshot.<hash12>", "version_id", "definition_hash",
"credentials_missing"}`; audit `workflow.source_drafted`. A workflow created from source and
not yet published is accepted (base = its newest draft); there `publish: true` is a 409 (a source
draft goes live only through `POST /publish`, R-10). `reuse_credentials` with `publish: false`
⇒ 409. `GET /workflows/{id}/source` also serves an unpublished source workflow (its newest draft).

### `POST /workflows/{id}/publish` — new optional query params
`version_id` (≤64), `force` (bool, default false), `reason` (≤500). The new path runs ONLY when
`version_id` is given or the workflow carries `_source_pack`; otherwise today's path unchanged
(Portal teach activation). New path: owner-or-admin; draft = `version_id` (must be a snapshot
row of that workflow with a source, else 404/409) or the newest source draft; needs a run with
`status='succeeded'`, `outcome='completed'` pinned to a draft whose definition hash (grants
stripped) equals the draft's — else 409 `extensions.reason = "no_passing_test_run"`, unless
`force=true` + non-empty `reason` (else 422). Publishes the next real version
(`next_published_version`) with the draft's source + skill refs. Response:
```json
{"id": "wf_leave_check", "status": "published", "version_id": "wfv_…", "version": "1.0.0",
 "draft_version_id": "wfv_…", "test_run_ids": ["run_…"], "forced": false}
```
Audit `workflow.published` + `{draft_version_id, draft_version, test_run_ids, forced, force_reason?}`.

### `POST /runs` (no contract change)
A run pinned to a snapshot version of a workflow carrying `_source_pack` (explicit
`workflow_version_id`, or the auto pin of a never-published one) ⇒ owner or admin only; others
403 `extensions.reason = "draft_owner_only"`, no run row.

## Tests (dev EKS, PG sidecar)

- New `services/tests/test_workflow_source_create_pg.py`: **20 passed** (15 test functions).
- Red-when-reverted, each mutation run on EKS (`-k` on the guarding test): snapshot marker,
  `find_source` snapshot exclusion, `publish` default true, seed skip, run owner gate, publish
  test-run gate (2 tests red), L3+ ⇒ publish_wide, pack-file id check, publish hand-over branch —
  **9/9 red** at the intended assertion.
- R-11, set of the brief (22 files: `test_workflow_source_edit_pg`, `…_credentials_pg`,
  `test_workflow_text_edit_route_pg`, `test_version_pin_pg`, `test_version_pin_api_pg`,
  `test_x1_shared_publish`, `test_dwf_lib_set_published`, `test_dwf_gate_doors`,
  `test_workflow_lifecycle_api`, `test_routes_workflow_drafts`, `test_workflow_visibility_doors`,
  `test_teach_activate_held`, `test_pack_sync_{plan,retire,run_pg,skip_older_pg,tenant_bound_skill_pg}`,
  `test_dwf_lib_shared_instances`, `test_workforce_seed_pack`, `test_pack_workflow_version_bump`,
  `test_run_start_{binding,not_runnable}`): origin/ci `3 failed, 334 passed, 1 skipped`; branch
  `3 failed, 334 passed, 1 skipped` — **identical failing list**:
  ```
  FAILED services/tests/test_dwf_lib_set_published.py::test_every_caller_of_the_door_refreshes_the_corpus
  FAILED services/tests/test_pack_sync_plan.py::test_the_manifest_lists_every_shipped_pack_exactly_once
  FAILED services/tests/test_workforce_seed_pack.py::test_every_shipped_pack_worker_passes_the_registry_naming_rule
  ```
  (pre-existing on ci HEAD: `workflow_seed.py` already flagged by the corpus grep; pack
  `mail-worker` in no manifest; `ams-w5-customer-vaccination-data` table columns. The new modules
  are not in the corpus-grep list — they call `refresh_published_examples`.)
- Wider sweep (108 files: `test_routes_runs*`, `test_run_*`, `test_pack_*`, `test_workforce_seed*`,
  `test_dwf_*`, `test_workflow_*`, `test_version_pin*`, `test_teach_activat*`,
  `test_mcp_credential_gate*`): ci `67 failed, 2350 passed`; branch `67 failed, 2350 passed` —
  identical lists (32 `test_pack_golden_lane`, 14 `test_pack_lint_user_text`, 5
  `test_run_recap_hook`, 3 `test_workflow_golden_run`, …, all pre-existing).

## Deviations / autonomous decisions

1. Test image: the existing ECR test image `frt/agentos/agentos-worker:test-dev-039fccde9480`
   (requirements.txt identical to 5fbeb4edc) instead of `python:3.12-slim` + pip; the pristine
   ci tree came from `git archive origin/ci` (no worktree to remove). Pod + secret deleted.
2. The R-8 gate lives in `_run_start_flow.py` (raised inside the pin transaction, so an auto
   snapshot is rolled back), not `_run_start_service.py` (499/500 LOC).
3. `locate_source_pack(tenant_id, wf_id, definition, worker_id)` — `wf_id` added (the compile
   entry needs it for table pins and error text).
4. Refusals added for fail-loud: `source-edits` `publish: true` on a never-published source
   workflow (409), `reuse_credentials` with `publish: false` (409), `definition.workflow_id` ≠
   stored id (422). Publishing a draft requires owner-or-admin (as source-edits).
5. New audit event `workflow.source_drafted` (source-edits drafts).

## Open / not done

- **R-7 "không có trong danh sách của người khác" is NOT guaranteed by `visibility: personal`**:
  the visibility rule (`membership_access`: no roster ⇒ visible to the tenant) shows a draft
  workflow of a worker without roster to the whole tenant. Not changed here (out of the
  reviewed design) — needs a decision (B) or a follow-up issue.
- OQ-5 consequence: `transform`/`report`/`action`/`notify`/… are L3+, so most real created
  workflows need an approver (`workflow.publish_wide`) to create.
- Stage 2 (contracts, allowlist, docs T-4/T-5), real E2E on CI (T-6) and the skill (T-8) not
  started. No `pack_lint` note for ids taken by created workflows (OQ-3 mentions it; not in this
  stage's brief).

## Rerun

Ad-hoc pod as in this stage (`agentos-test`, PG sidecar `frt/agentos/postgresql-pgvector:17.6-pgvector0.8.7`,
toleration `dedicated=agentos`, annotation `karpenter.sh/do-not-disrupt`), tree copied to `/work/branch`, then:
```
AGENTOPS_TEST_PG_URL=postgresql://postgres@127.0.0.1:5432/agentos_test PYTHONPATH=/work/branch \
  python -m pytest -p no:cacheprovider services/tests/test_workflow_source_create_pg.py -n 4 -q -p no:randomly
```
(once ECR auth is back, #2982: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_workflow_source_create_pg.py -n 4`).
