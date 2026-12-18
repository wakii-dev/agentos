# workflow-create-api — Stage 2 done (contracts, allowlist, docs: T-4, T-5 API part)

> Spec `docs/specs/workflow-create-api.html` · GitLab #3182 · branch `feat/3182-workflow-create-api`
> · not committed, not pushed. Reads `workflow-create-api-stage-1-done.md`.

## Files changed

| File | What |
|---|---|
| `contracts/openapi/agentos-core.yaml` | +171/-0 lines changed in place: new path, params, schemas (below) |
| `contracts/generated/python/openapi_models.py` | +98/-0 (generated) |
| `contracts/generated/ts/openapi.ts` | +161/-2 (generated; the 2 `-` lines are the GET /source description line and `status: "published" \| "dry_run"` widened to add `"draft"`) |
| `contracts/generated/rust/*` | unchanged (built from the JSON Schemas, not the OpenAPI file) |
| `.claude/skills/agentos-api/routes.json` | + `POST /workflows/source-creates`, + `POST /workflows/{wf_id}/publish`; notes of `source-edits` (`publish?`) and `POST /runs` (`workflow_version_id?`) extended |
| `.claude/skills/agentos-api/tests/test_agentos_api.py` | +2 tests |
| `.claude/skills/agentos-api/recipes.md` | recipe (a) "Cannot do" fixed (stale); recipe (f) `publish: false` note; new recipe (g) create from source (dry run → draft → pinned test run → read run → publish with `version_id`, force+reason only when no test can run); recipe (d) `draft_owner_only` |
| `.claude/skills/agentos-api/SKILL.md` | description + "What this skill cannot do" (stale: source-edits and source-creates exist) |
| `docs/specs/agentos-api-skill.html` | Context "Giới hạn biết trước" updated; Changelog row citing #3182 |
| `docs/specs/workflow-create-api.html` | §Tasks only: T-4 ✅, T-5 ✅ API part (skill `agentos-process-design` part still ⬜, with T-8) |

`contracts/` files are STAGED (`git add`): `scripts/contracts/check.sh` compares the worktree
with the index, so it can only pass once the regenerated files are in the index. Nothing else
is staged.

## Contract added (`contracts/openapi/agentos-core.yaml`)

- `POST /workflows/source-creates` — `operationId: create_workflow_from_source`, body
  `WorkflowSourceCreate`, 200 `WorkflowSourceCreated`, 401/403/409 (`ContractRouteConflict`)/422
  (`ContractRouteValidation`), as the `source-edits` entry.
- `components.schemas.WorkflowSourceCreate` (`additionalProperties: false`, mirrors
  `SourceCreateBody`): required `pack_id`, `workflow_id` (pattern `^[a-z][a-z0-9_]{2,79}$`),
  `name`, `description`, `definition`; optional `worker_id`, `visibility` (`$ref Visibility`,
  default `personal`), `changelog`, `dry_run`, `publish` (default false).
- `components.schemas.WorkflowSourceCreated`: `workflow_id, pack_id, worker_id, visibility,
  status (draft|published|dry_run), version, version_id?, definition_hash?, tables, steps,
  approval_required_steps, credentials_missing`.
- `POST /workflows/{wf_id}/publish`: optional query `version_id` (≤64), `force` (bool, default
  false), `reason` (≤500); description of the draft branch; response `422` added;
  `WorkflowPublished` + optional `draft_version_id`, `test_run_ids`, `forced`.
- `WorkflowSourceEdit` + optional `publish` (default true); `WorkflowSourceEdited.status` enum +
  `draft`; descriptions of `GET …/source` and `source-edits` mention the draft cases.

The two new schemas sit at the END of `components.schemas` on purpose: placed mid-file,
datamodel-codegen renumbered ~30 existing anonymous classes (`Status9`→…, `Table1`) — a
non-additive generated diff. At the end the Python diff is additions only.

## Exit gate (run)

- `make contracts-check` → `OK — contracts and generated clients are in sync.` (baseline before
  edits also OK). Toolchain via temporary symlinks to the main checkout's
  `scripts/contracts/{.venv,node_modules}`, removed afterwards.
- `git diff HEAD --stat contracts/`: python +98/-0, ts +161/-2, yaml +171/-0 (426+, 4-; the
  yaml/ts `-` lines are an edited description sentence and the widened enum).
- `uvx --with pytest pytest -q -p no:cacheprovider -c /dev/null .claude/skills/agentos-api/tests`
  → **47 passed** (45 before + `test_source_create_is_allowed_and_write_only_with_the_flag`,
  `test_publish_is_write_only_and_sends_its_query_on_post` — the latter proves `--query` is
  sent on a POST: `/api/workflows/wf_1/publish?version_id=wfv_1&force=true&reason=no+test+data`).
- `scripts/ci/tests/test_contract_shapes.py` → 16 passed (contract ↔ route pins unchanged).
- `grep -rn "không tạo được\|cannot create" .claude/skills/agentos-api docs/specs/agentos-api-skill.html` → nothing.

## Deviations

1. `WorkflowSourceEdited.status` enum widened with `draft` (needed: the route returns it); an
   existing enum gained a value, no field removed.
2. `POST /runs` note in `routes.json` extended with `workflow_version_id?` (recipe (g) step 3).
3. The stale "cannot edit steps" text was in recipe (a) and SKILL.md, not in recipe (f); both
   fixed. No stale "cannot create" sentence existed in the skill; the spec's Context had the
   stale limit and was updated in place.
4. Skill `agentos-process-design` (rest of T-5 / R-5) not touched — not in this stage's brief.
