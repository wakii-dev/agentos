# fix-worker-persona-name — handoff (2026-10-22)

Branch `fix/v3-worker-persona-name` (worktree `tmp/wt-persona`, cut from `origin/ci` `d7620b4`). Not committed.

## Symptom
CI boot (api + worker): `worker registry: SKIPPING invalid DB row worker_id='wk_850e9f9c291b'`
(+ `wk_880b458955cf`, `wk_168733c80687`) — `display_name '[DIEP TEST] An Sắp ca nhân viên không gán chức danh' does not match the persona naming rule`.

## Root cause (by layer)
| Layer | File | Finding |
|---|---|---|
| Reader (Validation) | `services/runtime/workers/registry.py` `Worker.check_display_name` → `_validate_display_name` | Enforces "An " + 1..3 capitalised words; `load_from_db` skips (TD-0160) a failing row. |
| Writer (roster, self-service) | `services/runtime/workers/roster_store.py::_check_display_name` (used by `create_worker`, `patch_worker` ← `POST`/`PATCH /workers`, `WorkerCreateDialog`) | **Deliberately did NOT enforce the rule** (only non-empty, ≤128). The `wk_` ids are this writer's (`new_worker_id`). Why not caught: no test asserted "every name the writer accepts, the reader loads"; tests happened to use valid names, one (`test_cursor_paging…`, "An Số 0") and the owner helper ("An Chủ <hex>") silently produced skipped rows. |

Other writers checked (all already went through the registry rule): admin `routes_workers_admin._validate_name`, `workforce_seed/loader._validate_worker_name`, `migrations/workflow_owner_backfill.unassigned_worker_name`, ETL `etl_v2/transforms.persona_display_name`, `migrations_run`/`registry.save_to_db`/bootstrap (via the `Worker` model), `unattributed_worker` ('' — exempt), `org_seed` (tenant only).

## Fix (generic tier — one rule module)
- **New** `services/runtime/workers/persona_name.py`: `validate_persona_name` (rule + ≤128 chars), `is_valid_persona_name`, `normalise_persona_name` (the ETL normaliser of 3c01d3d moved here; digit-led words glued to the previous word), `disambiguate_persona_name`, `PersonaNameError(ValueError)`.
- Reader: `registry._validate_display_name` is now an alias of the shared `validate_persona_name`.
- Writers: `roster_store._check_display_name` → shared rule, `RosterValidationError` → route `WORKER_INVALID` 422 (existing canonical error). Seed loader / O-7 backfill import the shared module; ETL transform delegates to `normalise_persona_name` (still `TranslateError` on failure).
- Callers fixed to valid names: `scripts/e2e/bank_statement_reconciliation_e2e.py` ("An Đối Soát E<ts>"), `services/tests/_workflow_owner_support.py` ("An Chủ W<hex>"), `test_workforce_workers_api.py` ("An Số A…E").

## AD (autonomous decisions)
- **AD-1** Interactive writers (`POST`/`PATCH /workers`) **refuse** (422) rather than normalise: silently rewriting a name a person just typed is surprising; it matches the admin route (422) and the dialog hint ("ví dụ: An Kế"). Reverses roster_store's old "rule not enforced for self-service" note — the reader enforced it anyway, so that note produced invisible workers.
- **AD-2** Non-interactive writers (ETL, repair migration) **normalise** with the same deterministic function.
- **AD-3** Original name kept as soft history in `workers.config_json.persona_name_repair = {from, to, at}` (no audit table for workers exists).

## Migration
`services/runtime/migrations/worker_persona_name_repair.py`, registered in `migrations/__init__.py::_apply_all` right after `_apply_tenant_id_not_blank_postgres` (after every worker seed/backfill). Selects non-empty names, repairs only invalid ones; collision on global `uq_workers_display_name_ci` → worker id glued to last word; un-normalisable (e.g. banned) → worker-id words; still invalid/taken → raises. Never deletes; second run changes 0 rows (tested).

## Tests (PG 5434, `-n 0`, private template)
- New `services/tests/test_worker_persona_name_boundary.py`: **19 passed** — rule/reader agreement, normaliser determinism + ≤128, POST 422, PATCH 422, roster_store named error, writer→reader round trip, migration (3 CI names + collision + banned + valid + blank, idempotent, original kept), registration order.
- Red-when-reverted: restoring the old `roster_store.py` → 3 writer tests FAIL.
- Related suites (33 files incl. `test_etl_v2_persona_name.py`, registry, roster API/contract, migrations, teach activation, tenant isolation, owner assign, seed pack): **538 passed, 1 failed** — `test_rc6_recording_bind_trial::test_mode_b_trial_replays_taught_recording`, red on clean HEAD worktree too (already TD-0659/TD-0690).
- ruff clean on touched files; `lint-guardrails.sh --staged` ALL CLEAN; `secret-scan.sh --staged` CLEAN; sizes within budget (roster_store 421, registry 397, migrations/__init__ 470).
- Private DBs dropped (4).

## Debt
TD-1500 (P3 ui): dialog has no client-side check of the rule; server message is English.

## Deploy note
On next api/worker boot the migration renames the 3 CI rows (e.g. `[DIEP TEST] An Sắp ca …` → `An DIEP TEST AnSắpCaNhânViênKhôngGánChứcDanh`); originals stay in `config_json`. Testers can rename via PATCH with a valid persona name.
