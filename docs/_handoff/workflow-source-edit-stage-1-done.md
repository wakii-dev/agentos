# workflow-source-edit — stage 1 done (2026-12-11)

## Files
- new `services/runtime/workforce_seed/workflow_source.py`: `locate_pack`, `find_source`,
  `compile_source`, `bound_tables`, `SourceError`, `FROZEN_KEYS`
- new `services/api/_workflows_source_edit.py`; `services/api/routes_workflows.py` includes it
- `services/runtime/migrations/_core_ddl_lifecycle.py`: `workflow_versions.source_json JSONB`
- `contracts/openapi/agentos-core.yaml` + generated TS / Python
- `services/ui-v2`: audit label `workflow.source_edited` (+ en, vi)
- skill `agentos-api`: `routes.json` (+2), `recipes.md` (f), `SKILL.md`, script refuses a body
  that carries the mask value `***`, tests; `docs/guide/agentos-api-skill.md` §4.2
- new `services/tests/test_workflow_source_edit_pg.py`

## Contract
- `GET /workflows/{wf_id}/source` → `{workflow_id, version, source_version, source_origin,
  pack_id, stale, definition}`
- `POST /workflows/{wf_id}/source-edits` body `{base_version, definition, changelog?, dry_run?,
  allow_stale_source?}` → `{workflow_id, status, version, version_id?, definition_hash?,
  base_version, source_version, stale, tables, diff}`; 409 / 422 as the spec lists
- audit event `workflow.source_edited`

## Tests (EKS pod, image `test-dev-b92f2f9e7513` + the branch's files)
- new file: 19 passed
- remove-the-check runs: 7 checks removed one at a time, each turned at least one test red
- skill: 44 passed (local); `ruff` clean; `tsc --noEmit` clean; `check:i18n` OK
- UI `auditEventCatalog` test: red only on `page_shot.capture` (red on `ci` before this branch)
- neighbouring backend tests (`-k` list in the spec's verification run): 5 failed, all 5 also
  fail on the image's own tree without this branch's files

## Not verified in this stage
- A shared pack with several tenant instances (`wf.<tenant>`): T-7 on CI.
- The publish gate hooks with a real credential set-up: T-7 on CI.

## Versions
No new dependency.
