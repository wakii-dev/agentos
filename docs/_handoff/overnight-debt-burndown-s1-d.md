# overnight-debt-burndown — S1 agent D (P1: TD-0235 · TD-0195 · TD-0373/0473 · TD-0318)

> Spec: `docs/specs/overnight-debt-burndown.html` (R-2). Tests: `AGENTOPS_TEST_PG_URL=…@127.0.0.1:5434/agentos`, `-n 0 -p no:randomly`. Port 5433 not used. No commit, no stash. TECHDEBT/tracker not edited (orchestrator is the only writer).

## Verdicts for the ledger

| TD | Verdict | Fix (generic tier) | Red-when-reverted test |
|---|---|---|---|
| TD-0235 | **Done** | `db_bulk_insert` now fails loud and is all-or-nothing. Any rejected row raises the new `BulkInsertError`, and `_conn()` rolls back the whole batch. The message holds only the row index, the error class and the SQLSTATE, constraint and column names. The driver message is suppressed (`from None`) because PG's "Failing row contains (…)" echoes row values. The row is never logged. The non-dict row error no longer reprs the row. `count` is now the rows actually written (rowcount). New keys: `rows_attempted` and `duplicates_skipped` (rows skipped by ON CONFLICT). Revert also showed the old code lost the good rows after a failure (`InFailedSqlTransaction`) while still reporting success. | `test_db_insert_skill.py::test_db_bulk_insert_{rejected_row_fails_loud_and_writes_nothing, reports_duplicates_separately_from_written, non_dict_row_error_has_no_row_value}` |
| TD-0195 | **Done** | Raw-file `infer-join` is now sheet-aware. It takes new `left_sheet`/`right_sheet` form fields and forwards them through the v2 wrapper. `_intake_sampling._join_sheet` reuses `excel_sheets.list_sheets` and `resolve_configured_sheet`, and the read goes through `csv_io.read_excel_robust(sheet_name=…)`. Outcomes: several visible sheets and no name ⇒ 400 `SHEET_REQUIRED {sheets, filename}`; unknown name ⇒ 400 `SHEET_NOT_FOUND`; a sheet name sent in persisted-source mode ⇒ 422 `MIXED_SAMPLE_MODES`; a single visible sheet ⇒ read as before. `csv_io.py` is untouched. | `test_intake_infer_join_sheet.py` (4) |
| TD-0373 + TD-0473 | **Done** | New idempotent migration `migrations/unattributed_worker.py` seeds `__unattributed__`: archived, `display_name=''`, `WHERE NOT EXISTS`. It is wired in `_apply_all` right after `worker_service_grants`, after `agentos_core` creates `workers`. The constant in `worker_invocation_writes.py` now imports `UNATTRIBUTED_WORKER_ID` from that module, so the literal has one owner. `_run_lifecycle_service.py` and `governance.py` needed no change: the first imports the constant, and the second keeps `__governance__` for real gates. | `test_unattributed_worker_pg.py::test_dynamic_node_is_attributed_to_unattributed_not_governance` (+ seed run twice ⇒ exactly 1 row) |
| TD-0318 | **Done (repo side)** · External residue | New setting `config_infra.get_db_migrate_url()` reads `AGENTOS_DB_MIGRATE_URL`. A blank or unset value falls back to `config.get_db_url()`. Only `migrate.py` (the gated Helm migrate Job) uses it. | `test_migrate_entrypoint.py::test_migrate_main_uses_the_direct_migrate_dsn_and_is_idempotent` (full migrate ×2 on a fresh DB through the migrate DSN while the runtime DSN is unusable; also asserts the sentinel exists once) + fallback test |

**TD-0318 residue (not in my files, so not done):**
- (a) Per-pod boot migration still uses the runtime DSN. `PgStore.__init__` calls `migrations.ensure_schema(self.dsn, self._conn)` (`services/runtime/store.py:188`). Before the runtime DSN moves behind PgBouncer, it needs either the migrate DSN or a skip when pooled.
- (b) The Helm values and `env.ci` for `agentos-{api,worker}` must set `AGENTOS_DB_MIGRATE_URL` on the migrate Job. That is infra/DevOps work.

Suggest keeping one Open line for (a)+(b).

## Files changed (all inside my ownership)
- `services/runtime/activities/db_bulk_insert.py`
- `services/api/_intake_sampling.py`, `services/api/_intake_routes_read.py`, `services/api/routes_v2_setup_build.py`. This is the route wrapper: +2 Form fields. I shortened its comment to stay at 399/400 LOC.
- `services/runtime/migrations/unattributed_worker.py` (new), `services/runtime/migrations/__init__.py`. That file has +2 lines, offset by collapsing a 3-line import, so it stays at 499/500.
- `services/runtime/specs/worker_invocation_writes.py`
- `services/api/config_infra.py`, `services/runtime/migrate.py`
- Tests: `services/tests/test_db_insert_skill.py`, `test_intake_infer_join_sheet.py` (new; `test_routes_intake.py` is at its LOC ceiling), `test_unattributed_worker_pg.py` (new), `test_migrate_entrypoint.py`

## Contract and shape changes
- `db_bulk_insert` return: `{table, count, rows_attempted, duplicates_skipped, skipped_columns}`. The new keys are additive. `count` is now honest: written rows only. It raises `BulkInsertError` (a `RuntimeError`) on a rejected row.
- `POST /teach/{sid}/intake/infer-join` and `/v2/setup/teach/{sid}/intake/infer-join`: new optional form fields `left_sheet` and `right_sheet`, and new 400 codes `SHEET_REQUIRED` and `SHEET_NOT_FOUND`. FE `lib/api.ts::inferJoin` has no caller in `ui-v2`, so no FE change is needed.
- New env `AGENTOS_DB_MIGRATE_URL`. It is optional and must never be logged.

## Evidence
- New and touched tests: 25 passed. Reverting the 5 fix files turned 6 tests red: all 4 infer-join tests, the unattributed-worker test and the migrate-DSN test. The 3 bulk tests were red on revert as well. Every file was restored afterwards and `git diff --stat` was checked.
- Regression: 29 related modules plus `test_mre_risk_gating.py` gave 384 passed and 10 failed. 9 of the 10 are **pre-existing**: they fail identically with all 8 of my source files reverted to HEAD.
  - `test_session_remediations_migration_pg::…dependency_order`: the last call is `_apply_workflow_owner_backfill_postgres`, which predates this work.
  - `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes`: `routes_v2_setup_recordings.py:31`, a Form forwarded as a `SimpleNamespace`.
  - `TestSampleColumns` ×6: `OBJECT_STORE_UNAVAILABLE`, because the env has no MinIO. `test_intake_sheet_pick_route.py` ×4 fails for the same reason.
  - `test_migration_ddl_guards::test_narrowed_guard…`: database `agentos` does not exist on :5434.
- The 10th, `test_temporal_governance_gate::…escalate_approve_proceeds`, failed once with my changes, then passed 16/16 twice and also passed at baseline. It is a timing flake, not a regression.
- `ruff` is clean. Sizes are within budget. `scripts/secret-scan.sh` on all my files: BLOCK=0 WARN=0 → CLEAN.
- Migration idempotency was proven by running `migrate.main()` twice on a fresh DB plus `apply_postgres` twice on the template clone.

## Notes for the orchestrator
- During my run another agent's in-flight edit briefly broke `import services.runtime.devices` (`cancel_for_device`). It was resolved by the time of my final runs.
- Not verified: kind deploy and E2E through the ingress (that is S3).
