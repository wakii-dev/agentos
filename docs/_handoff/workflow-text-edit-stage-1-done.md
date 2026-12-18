# workflow-text-edit — Stage 1 done (T-1, T-2)

> Spec `docs/specs/workflow-text-edit.html` · GitLab #3053 · branch `feat/3053-workflow-text-edit` · 2026-12-10
> Not committed, not pushed, not deployed. T-3 (skill), T-4 (review, scan, MR), T-5 (E2E on CI) are open.

## Files

| File | State | Lines |
|---|---|---|
| `services/runtime/workflow_text_fields.json` | new | 15 |
| `services/runtime/workflow_text_edit.py` | new (pure) | 303 (budget 500) |
| `services/api/_workflows_text_edit.py` | new | 274 (budget 500) |
| `services/api/routes_workflows.py` | +4 lines (include_router) | 445 (ratchet ceiling 532) |
| `contracts/openapi/agentos-core.yaml` | +2 paths, +6 schemas | |
| `contracts/generated/ts/openapi.ts`, `contracts/generated/python/openapi_models.py` | regenerated | |
| `services/tests/test_workflow_text_edit.py` | new | 320 |
| `services/tests/test_workflow_text_edit_route_pg.py` | new | 441 |
| `docs/specs/workflow-text-edit.html` | §Changelog, §Autonomous Decisions (AD-1..AD-13), §Tasks T-1/T-2 | |

The regenerated Python client renumbers anonymous enums (`Status7` → `Status8` …) because one inline
`status: enum [published]` was added. Nothing in `services/`, `scripts/` or `apps/` references a `StatusN` name (grep).

## Allowlist (`workflow_text_fields.json`)

```json
{"version": 1,
 "collections": {"steps": "id", "inputs": "name"},
 "fields": ["steps.*.title", "steps.*.payload.title", "steps.*.payload.summary",
            "steps.*.payload.approver_hint", "inputs.*.label", "inputs.*.note"]}
```

A path is the pattern with `*` replaced by the step `id` / input `name`:
`steps.s09_approval.payload.summary`, `inputs.from_date.label`.

## Contract as implemented

### `GET /workflows/{wf_id}/texts` — permission `workflow.read`

Visibility = `GET /workflows/{wf_id}` (`routes_workflows._load_owned_workflow`: tenant, R-7 visibility, platform admin reads any tenant).

```json
200 {"workflow_id": "…", "version": "1.0.0",
     "texts": [{"path": "steps.s01_read.title", "text": "…"}]}
```

Order: steps in definition order (per step: title, payload.title, payload.summary, payload.approver_hint), then inputs (label, note).
Only fields that exist and are strings. Errors: 401 · 403 `PERMISSION_DENIED` (+ `permission`) · 404 `WORKFLOW_NOT_FOUND` · 409 `RESOURCE_CONFLICT` when the workflow is not `published`.

### `POST /workflows/{wf_id}/text-edits` — `workflow.edit` AND `workflow.publish` (+ `workflow.publish_wide` when visibility is department / tenant / ho)

```json
{"base_version": "1.0.0",                       // required, 1..64 chars
 "edits": [{"path": "…", "text": "…"}],         // 1..100 items; path 1..300; text ≤ 4000 at the edge, ≤ 2000 by rule
 "changelog": "…"}                              // optional, ≤ 500; default "sửa câu chữ: N chỗ"
```

Unknown body fields are refused (`extra="forbid"`).

```json
200 {"workflow_id": "…", "status": "published", "version": "1.1.0", "version_id": "wfv_…",
     "definition_hash": "…",
     "changed": [{"path": "…", "before": "…", "after": "…"}]}
```

`changed` holds only the edits whose text differs from the base version.

| Status | `code` | When |
|---|---|---|
| 401 | (legacy body) | no token |
| 403 | `PERMISSION_DENIED` + `permission` | missing `workflow.edit` or `workflow.publish` (RBAC gate) |
| 403 | `PERMISSION_DENIED` | not the owner and not admin; wide visibility without `workflow.publish_wide` |
| 404 | `WORKFLOW_NOT_FOUND` | missing, or another tenant's (non-admin) |
| 409 | `RESOURCE_CONFLICT` | not `published` (resolution points to `PUT /workflows/{wf_id}`); `base_version` ≠ running version (`location.field = base_version`, detail names the running version); nothing changed; no owning digital employee; `PublishRefused` from `publish_version` / `set_published` (detail carries the reason code and sentence) |
| 422 | `VALIDATION_ERROR` | bad edits: `errors[] = {code, detail, pointer, location}` with `pointer` = the edit path |
| 422 | FastAPI `{"detail": [...]}` | malformed body (pydantic) |

`errors[].code`: `PATH_NOT_ALLOWED` · `UNKNOWN_ITEM` (no such step / input) · `FIELD_MISSING` (absent or not a string) ·
`AMBIGUOUS_PATH` · `DUPLICATE_PATH` · `EMPTY_TEXT` · `TEXT_TOO_LONG` · `PLACEHOLDERS_CHANGED` (detail lists "thiếu …; thừa …") ·
`INVALID_EDIT`. Every problem of the request is listed; nothing is written when any exists.

Audit `workflow.text_edited` (tenant = the workflow's):
`{workflow_id, base_version_id, base_version, new_version_id, new_version, changes: [{path, before, after}]}`.

Transaction: `SELECT … FROM workflows … FOR UPDATE` → status and ownership re-checked on the locked row → running version read →
`base_version` compare → `apply_edits` → `publish_version(skill_refs=<base's>)` → `set_published(source="text_edit")`. Any refusal rolls
all of it back. `refresh_published_examples` and the audit row come after commit (same as restore).

## Decisions (full table: spec §Autonomous Decisions)

- **Base definition (AD-1).** `workflows.definition_json` and the current `workflow_versions.definition_json` CAN differ: `GET /workflows/{id}` heal-persists into the live row, and `authorize_stored_workflow_schedule` re-stamps a grant there. A new shift of a published workflow is pinned by `ensure_pin` → `resolve_pin` to the highest real published version and the worker loads that row (`load_pinned_definition`), so both routes read `resolve_pin`'s row. After an edit the live row is overwritten with the new version's definition (as restore does); drift that existed only on the live row is not carried.
- **Raw-dataset grant (AD-2).** Carried verbatim from the base version; `stamp_raw_dataset_grant` is not called. Test `test_a_stored_grant_is_carried_unchanged`.
- **Dots in ids (AD-3).** Paths are never split on dots; a dotted id is addressable. A path produced by two locations (duplicate ids) is left out of the list and refused (`AMBIGUOUS_PATH`).
- **No `tenant` query (AD-11).** A platform admin edits any tenant's workflow through `load_for_write(is_admin)`.
- **Mount (AD-12).** One `include_router` in `routes_workflows.py`; the fallback through `_workflows_lifecycle_routes` was not needed.
- **Pinned schedules (AD-13).** A schedule with `pin_policy='pinned'` keeps running its pinned version after a text edit.

## Review Pass 1 (2026-12-10) — changed after the runs below, NOT rerun

- **Live-row grant (AD-14).** `set_published` now gets the new definition with the live row's own `_authorization_grants` (`_keeping_live_grants`); the version row still carries the base's grant. Scheduled firings check the live row's grant. New test `test_the_live_row_keeps_its_own_grant` (2 cases).
- **`INVALID_CHARACTERS`.** Control characters (not tab / line breaks) and lone surrogates in a text are a 422. New pure test `test_a_character_the_database_cannot_store_is_refused` (4 cases).
- Rerun needed on EKS: `services/tests/test_workflow_text_edit.py`, `services/tests/test_workflow_text_edit_route_pg.py`. The counts below (54 / 30) predate these changes.

## Exit gate

Cluster path: `aws ecr get-authorization-token` (profile `agentos-dev`) still returns an error (exit 254), so `scripts/test-eks.sh` was not usable.
Ran in an own Job `text-edit-test-7a84d6` (ns `agentos-test`, context `eks-agentos-dev`): PG sidecar `frt/agentos/postgresql-pgvector:17.6-pgvector0.8.7`
+ the test image already in the registry `frt/agentos/agentos-worker:test-dev-a8c6185108b7-dirty-1796928463` (instead of `python:3.12-slim` + pip:
same dependency set as `test-eks.sh`; the tag says it was built from a dirty tree at `a8c618510`; `services/requirements.txt` and `infra/docker/test.Dockerfile` do not differ between `a8c618510` and HEAD),
random PG password in a Secret, `karpenter.sh/do-not-disrupt`. Working tree and a `git archive origin/ci` export (`cb812741c` = this branch's base) were copied in.
Job and Secret deleted afterwards; the other agent's pods were not touched.

New tests (`pytest -n 4 -ra services/tests/test_workflow_text_edit.py services/tests/test_workflow_text_edit_route_pg.py`):

```
4 workers [84 items]
======================= 84 passed, 4 warnings in 15.00s ========================
rc=0
```

Per file (junit): `test_workflow_text_edit` 54 · `test_workflow_text_edit_route_pg` 30.

New + 20 existing files (`test_workflow_lifecycle_api`, `test_x1_shared_publish`, `test_workflow_visibility_doors`, `test_phase3_crud`,
`test_dwf_lib_set_published`, `test_s1e_pack_tables_admin`, `test_api_route_prefixes`, `test_error_contract_inventory`,
`test_error_contract_real_routes`, `test_rbac_deny_envelope`, `test_permission_shims`, `test_rbac_matrix`, `test_workflow_owner_assign`,
`test_workforce_contract`, `test_run_status_contract`, `test_kb_openapi_route_coverage`, `test_dataset_read_access`,
`runtime_proof/test_proof_lifecycle_e2e`, `runtime_proof/test_proof_orphan_schedule`, `scripts/ci/tests/test_contract_shapes`):

```
head:
FAILED scripts/ci/tests/test_contract_shapes.py::test_every_exclude_path_points_at_a_real_tree
FAILED scripts/ci/tests/test_contract_shapes.py::test_dead_exclude_detection_ignores_only_gitignored_local_trees
============= 2 failed, 372 passed, 5 warnings in 69.40s (0:01:09) =============
origin/ci (same 20 existing files):
FAILED scripts/ci/tests/test_contract_shapes.py::test_every_exclude_path_points_at_a_real_tree
FAILED scripts/ci/tests/test_contract_shapes.py::test_dead_exclude_detection_ignores_only_gitignored_local_trees
============= 2 failed, 288 passed, 5 warnings in 62.34s (0:01:02) =============
```

Failing lists are identical (372 = 288 + 84 new). Both reds come from the pod, not the code: the copied tree has no `.git` and no
`scripts/contracts/.venv` (`fatal: not a git repository`; `assert ['scripts/contracts/.venv/**'] == []`). The same file in the real
checkout (it needs no database): `.venv/bin/python -m pytest scripts/ci/tests/test_contract_shapes.py -q` → `16 passed in 3.22s`.

Mutation check of the route tests (run in the pod on a copy; each rule removed from `_workflows_text_edit.py` turned exactly the expected test red):
skill_refs not carried · no `workflow.publish` dependency · base read from the live row · no `base_version` compare · no `publish_wide` check ·
no owner gate · ownership skipped · no "nothing changed" · status not required · audit dropped → 10 of 10 detected.

Static:

```
$ .venv/bin/ruff check <5 changed .py files>
All checks passed!
$ make contracts-gen
[contracts/gen] done — 3 languages generated from 1 contract set
$ GIT_INDEX_FILE=<scratch copy of the index with contracts/ added> make contracts-check
[contracts/check] OK — contracts and generated clients are in sync.
$ GIT_INDEX_FILE=<scratch index with the stage's files added> bash scripts/lint-guardrails.sh --staged
ALL CLEAN
$ GIT_INDEX_FILE=<same> bash scripts/secret-scan.sh --staged
BLOCK=0  WARN=0  INFO=0
CLEAN
$ .venv/bin/python scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json
Error-contract baseline guard passed: no new raw UI render risks.
```

`make contracts-check` on the real index exits 2 until the regenerated files are staged: the check compares the worktree with the index,
and nothing was staged in this stage (no commit). The scratch-index run is the same check against "what would be staged".
The contracts toolchain was not installed in this checkout; `bash scripts/contracts/install.sh` was run once
(`scripts/contracts/node_modules`, `scripts/contracts/.venv`, both gitignored; cargo-typify 0.8.0 was already present).

Import check: `import services.api.routes_workflows, services.api._workflows_text_edit, services.runtime.workflow_text_edit` → ok locally.
`import services.api.app` needs `AGENTOS_DB_URL` (exit 1 locally, unrelated to this change); the route tests import it under the harness in the cluster.

`git status --short` (this stage's files; the other untracked paths were there before and were not touched):

```
 M contracts/generated/python/openapi_models.py
 M contracts/generated/ts/openapi.ts
 M contracts/openapi/agentos-core.yaml
 M services/api/routes_workflows.py
?? docs/_handoff/workflow-text-edit-stage-1-done.md
?? docs/specs/workflow-text-edit.html
?? services/api/_workflows_text_edit.py
?? services/runtime/workflow_text_edit.py
?? services/runtime/workflow_text_fields.json
?? services/tests/test_workflow_text_edit.py
?? services/tests/test_workflow_text_edit_route_pg.py
```

## Not done / not verified

- The pure test was NOT run on the dev machine: `services/tests/conftest.py` raises at import without `AGENTOPS_TEST_PG_URL`. It ran in the cluster with the PG tests.
- The full `services/` suite was not run; only the 22 files above.
- Not deployed; no call through the real ingress yet (T-5). HR-12a itself was not read or edited.
- No senior review (G8) and no commit-time scan of the final diff yet (T-4); the secret scan above covered this stage's files only.
- GitLab issue #3053 was not updated from this stage.
- `test_contract_shapes` could not be shown green inside the pod (needs a git checkout); shown green in the real checkout instead.

## For the next stage

- T-3: the skill's `routes.json` needs `GET /workflows/{wf_id}/texts` (read) and `POST /workflows/{wf_id}/text-edits` (write call). Recipe: GET texts → keep `version` → POST with `base_version` → on 409 with `location.field = base_version` read again.
- A 422 lists every bad edit in `errors[]`; the skill should print `pointer` + `detail` for each.
- Texts edited on the DB are replaced when a pack with a higher version is installed (OQ-1); the audit row holds every before/after for copying into the pack.

## Rerun after review Pass 1 (2026-12-11)

Reviewer patches kept as they are: `_keeping_live_grants` (`services/api/_workflows_text_edit.py`, AD-14), the `INVALID_CHARACTERS` rule
(`services/runtime/workflow_text_edit.py`), new tests in both test files. This supersedes the counts above (84 → 90 new tests) and the
"live row is overwritten" sentence of AD-1 for the grant block: the live row keeps its own `_authorization_grants`, the version row keeps the base version's.

Own Job `text-edit-test-2a05c4` (same shape and image as before; ECR token still denied, exit 254), deleted afterwards with its Secret.
Baseline = `git archive cb812741c` (`origin/ci` = merge-base, unchanged).

```
new files:           90 passed (test_workflow_text_edit 58 · test_workflow_text_edit_route_pg 32)
new + 20 neighbours: 2 failed, 378 passed     (head)
20 neighbours:       2 failed, 288 passed     (cb812741c)
after the wording fix below, the four named files
(text_edit, text_edit_route_pg, workflow_lifecycle_api 40, dwf_lib_set_published 9): 139 passed
```

Failing list, head and baseline, identical to each other and to the first run (378 = 288 + 90):
`scripts/ci/tests/test_contract_shapes.py::test_every_exclude_path_points_at_a_real_tree`,
`…::test_dead_exclude_detection_ignores_only_gitignored_local_trees` (pod has no `.git` / `scripts/contracts/.venv`). No test failed because of the patches.

Mutation check of the two patches (in the pod): passing the plain `definition` to `set_published` → `test_the_live_row_keeps_its_own_grant[True]`
and `[False]` red; `if _UNSTORABLE.search(text)` disabled → the 4 cases of `test_a_character_the_database_cannot_store_is_refused` red.

Which characters really fail the JSONB insert (probe on the pod's PG 17 through the repo adapter `workflow_versions._common.as_jsonb`, temp table):

| Text contains | INSERT | Refused by the rule |
|---|---|---|
| NUL `\x00` | fails: `UntranslatableCharacter: unsupported Unicode escape sequence` | yes |
| lone surrogate `\ud800` | fails: `InvalidTextRepresentation: invalid input syntax for type json` | yes |
| BEL `\x07`, ESC `\x1b`, DEL `\x7f` | stored, round-trips equal | yes |
| tab, `\n`, `\r` | stored | no |

So the review's statement "JSONB cannot store control characters" holds for NUL and lone surrogates only. The rule is unchanged (the other control
characters are still refused, as not belonging in a display text); the wording was corrected in the code comment, the problem message
(`câu chữ chứa ký tự điều khiển, không dùng được trong câu hiển thị`), the test docstring and AD-14. The probe was a one-off script, not a repo test.

Static, rerun: `ruff check` on the 5 Python files → All checks passed · `lint-guardrails.sh --staged` (scratch index) → ALL CLEAN ·
`make contracts-check` (scratch index) → OK, in sync. Sizes: `_workflows_text_edit.py` 293, `workflow_text_edit.py` 313, tests 331 / 467.

Not verified in this rerun: the scheduled-firing path itself (that a schedule reads the grant from the live row was read by the reviewer in
`services/runtime/workflow.py`, not exercised by a test here); the full `services/` suite; anything through the real ingress. The OpenAPI text does
not list the `errors[].code` values, so `INVALID_CHARACTERS` needed no contract change. Open from the review: the owner's decision on `inputs.*.label`
(it is also a chat slot cue, `services/runtime/intent/slot_cues.py`) and a tech-debt issue for restore.
