# teach-recorded-workflow-e2e — Stage 0 done (schema)

> 2026-10-21 · Reads: spec + gap · Agent sections: `-stage-0-S0A.md` (contracts/ADR), `-stage-0-S0B.md` (DDL), `-stage-0-S0C.md` (fixtures)

## Exit gate (orchestrator re-ran)
- `make contracts-check` → exit 0 ("contracts and generated clients are in sync").
- `pytest -n 0 services/tests/test_teach_recorded_migrations.py` (PG 5434) → 28 passed.
- `scripts/secret-scan.sh services/tests/fixtures/teach_recorded` → BLOCK=0 WARN=0 INFO=0 CLEAN.

## Scope
| T | Status | Evidence |
|---|---|---|
| T-0 | 🟡 synthetic (AD-1) | 3 e-invoice xlsx + BI csv UTF-16 + rules.md (9 rules) + expected (88/4/4/9) + generic_warehouse set; build_fixtures.py byte-identical rebuild |
| T-1 | ✅ | 13 routes in OpenAPI, edge-job kinds + profile, recording-param-schema.schema.json, ADR HTML ×2 + 0090/0091 |
| DDL (AD-3) | ✅ | 6 tables + edge_jobs widen (run_id nullable, profile/test_replay_id/probe_id, chk_edge_jobs_linkage), registered in `_steps_platform._apply_teach_recorded_workflow_postgres` |

## Carry into Stage 1 (known reds — expected until owners land)
- Rust: `EdgeJobKind` new variants break exhaustive matches (`apps/cowork/src-tauri/src/enforcer.rs:175,:483`, gateway `tests/contracts_edge_job.rs`) ⇒ T-7.
- `test_edge_job_level`, `test_de_enrolment` red until T-4 adds levels for new kinds + registers device routes; `devices/jobs.py::JOB_KIND_VALUES` ⇒ T-4.
- `test_contract_shapes[WorkflowUpdated]` red on clean HEAD (pre-existing) ⇒ ledger.
- Request: `edge_test_replays.param_schema_hash` column ⇒ T-4 (owns `migrations/edge_test_replays.py` in Stage 1).
- OQ-8: Chrome 137+ ignores `--load-extension` (verified); force-install needs managed device (partly verified) ⇒ AD-4 stands (`profile_unavailable`).
