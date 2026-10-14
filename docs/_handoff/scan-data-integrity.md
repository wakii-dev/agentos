# Data Integrity Scan (ERD → ORM) — frt-aix-bo

**Mode:** read-only diagnostic. No code modified. Live `agentops` DB never mutated (only `information_schema`/`pg_catalog` SELECTs). Two apply-tests ran on throwaway DBs (`agentops_scan_*`), both dropped.

**Method:** reconstructed ERD from `services/runtime/migrations/` (Phase-4 `__init__.py` + phase3/4b/4c + ~50 per-feature modules), diffed vs the ORM (`store.py`, `test_store_fixture.py`, `*_store.py`), and diffed both vs the REAL deployed schema (68 public tables + `domain.*`) via live introspection. Migration crash + a second migration gap were reproduced on throwaway PG DBs.

Builds on known context (SQLite test path; fresh-DB `migrations.apply` crash). Both re-confirmed by execution below; not re-litigated.

---

## ERD summary (core tables — as deployed in live `agentops`)

| table | key cols | PK | FKs (ON DELETE) | tenant_id? | status/role CHECK |
|---|---|---|---|---|---|
| `runs` | workflow_id, status, inputs_json, workspace, tenant_id | `run_id` | workflow_id→workflows.id (RESTRICT) | yes (nullable, backfill from `inputs_json->>'chain'`) | `pending,running,awaiting_approval,succeeded,failed,cancelled` |
| `run_steps` | run_id, step_id, step_type, status | `id` bigserial | run_id→runs.run_id (NO ACTION) | no (via run) | `running,succeeded,failed,skipped` |
| `approvals` | run_id, step_id, status, signatures_json, required_approvers | `approval_id` | run_id→runs.run_id (NO ACTION) | yes (nullable) | `pending,approved,rejected` |
| `sessions` | key, encrypted(bytea), actor, source_system | `key` | none | yes `NOT NULL DEFAULT '__legacy__'` | none |
| `session_agent_binding` | session_key, agent_id, service_eligible | (session_key,agent_id) | **none** | no | none |
| `agents` | agent_id, archetype, status, config_json | `agent_id` | none | no | `active,disabled,deprecated,archived` |
| `workflows` | id, name, definition_json, status, input_count*, step_count* | `id` | none | yes (nullable) | `draft,active,archived` |
| `workflow_schedules` | workflow_id, cron_expression, schedule_mode | `id` | workflow_id→workflows.id (NO ACTION) | no | `schedule_mode: auto,manual,paused` |
| `tasks` | title, status, assigned_agent_id, tenant_id | `id` uuid | parent_task_id→tasks.id; assigned_agent_id→agents.agent_id | yes (nullable) | `pending,claimed,in_progress,completed,cancelled` |
| `agent_invocations` | agent_id, run_id, task_id(text), status, output_json | `invocation_id` | agent_id→agents (RESTRICT), run_id→runs (SET NULL) | yes (denorm, nullable) | none in DB (`ai_invocations` has its own) |
| `contributions` | run_id, invocation_id, agent_id, task_id(uuid), role | `id` bigserial | run_id→runs.run_id (SET NULL) | yes (denorm) | `role: contributor,reviewer,accountable,delegator` |
| `policy_decisions` | invocation_id, policy_name, effect, tenant_id | `id` bigserial | invocation_id→agent_invocations (SET NULL) | yes (backfill) | `effect: allow,deny,require_human` |
| `team_sessions` | tenant_id, data(jsonb blob) | `id` | none | yes `NOT NULL` | none (data shape unvalidated) |
| `team_chat_messages` | session_id, tenant_id, role, content | `id` | **none** | yes `NOT NULL` | `role: user,assistant,tool` |
| `tenants` | slug, display_name, status | `slug` | — | (registry, not FK target) | `active,inactive` |
| `recording_sessions_live` | session_id, agent_id, tenant_id, kind, status | `recording_id` | **none** | yes `NOT NULL` | `kind: record,test_run` / `status: active,closing,closed` |

`*` `workflows.input_count/step_count` are PG `GENERATED ALWAYS AS (jsonb_array_length(...)) STORED`; SQLite TestStore = plain `INT DEFAULT 0` (see fidelity #5).
Positive: live status CHECK vocab matches the code writers exactly (derived in `migrations/status_checks.py`); `set_run_status` only ever writes `RunStatus` enum values (`executor.py:41,213-228`, `workflow.py:1068,1161`). No status-vocab drift found.

---

## DRIFT table (ERD vs ORM)

| # | issue | table.column | code ref (file:line) | sev |
|---|---|---|---|---|
| D1 | **Fresh-DB migrate chain crashes**: `migrations.apply` runs Phase-4 `_apply_workflows_tenant` (`CREATE INDEX … ON workflows`) BEFORE `workflows` is created (Phase-3 runs last). Reproduced: `UndefinedTable: relation "workflows" does not exist`. | workflows (missing at apply time) | `migrate.py:54-57`; `migrations/__init__.py:_apply_all` calls `_apply_workflows_tenant_postgres`; `migrations/workflows_tenant.py:38` (CREATE INDEX); table created only in `migrations_phase3.py:60` | **P0** |
| D2 | **Orphan migration**: `phase4/workflow_drafts_extend.sql` (adds `owner_role/created_by/published_at`) is NOT wired into any apply chain (no reference anywhere). Repo INSERTs all 10 cols. Reproduced on fresh schema: `UndefinedColumn: owner_role`. Live dev DB + SQLite TestStore both carry the cols → masks it. | workflow_drafts.owner_role / created_by / published_at | producer `api/repos/workflow_drafts.py:87-90`; base CREATE `migrations/__init__.py:314` (7 cols only); orphan SQL `migrations/phase4/workflow_drafts_extend.sql` | **P1** |
| D3 | Missing FK **+ type mismatch**: invocation→task link can't be enforced; `task_id` is `TEXT` here but `tasks.id` is `UUID`. | agent_invocations.task_id (text) → tasks.id (uuid) | written `store`/runtime; tables `migrations/__init__.py:212`, `phase4/phase4b_tasks_extend.sql` | P2 |
| D4 | Logical FKs with no constraint (audit/lineage integrity not enforced). `audit_core_fk.py` adds `agent_invocations.run_id/agent_id`, `contributions.run_id`, `policy_decisions.invocation_id` — but NOT these. | contributions.invocation_id, contributions.task_id(uuid), idempotency_keys.invocation_id, evidence_refs.invocation_id → agent_invocations | `migrations/audit_core_fk.py`; `phase4/postgres.sql` | P2 |
| D5 | No FK on the session↔agent reuse seam or the chat transcript → orphan bindings/messages possible (cleanup is app-only). | session_agent_binding.(session_key→sessions.key, agent_id→agents.agent_id); team_chat_messages.session_id→team_sessions.id; recording_sessions_live.session_id/agent_id | `migrations/__init__.py:131`; `migrations/team_chat_messages.py`; `recording_sessions_live.py` | P2 |
| D6 | Tenant columns are free `TEXT`, no FK to `tenants.slug`; `NULL`/`''`/`'__legacy__'` sentinels carry semantic meaning (visible-to-all). Intentional, but no referential guard against typo'd tenant. | runs/approvals/tasks/workflows/policy_decisions/agent_invocations.tenant_id | `store.create_run` `store.py:281`; many | P3 |
| D7 | Provisioned-but-unused table (no INSERT/SELECT in app code outside its isolation test) — dead schema. | tenant_cost_ledger.* | `migrations/multi_tenant.py:30-48` (self-documented as unused) | P3 |
| D8 | JSONB blobs the code structurally assumes but does not validate against a schema at the boundary (a malformed blob surfaces as a runtime KeyError/None deref, not a write rejection). | team_sessions.data (entry_mode/phase/analysis/…), team_chat_messages.tool_calls/analysis_snapshot, approvals.signatures_json | `api/teams_session_store.py:97-126`; `store.py` `_approval_view` `store.py:678` | P2 |

---

## SQLite-vs-PG fidelity gaps (tests green, prod can break)

The test path forces SQLite (`conftest.py:_ensure_test_db_url` → `AGENTOPS_DB_URL=sqlite:///…`; `store.Store()` returns `TestStore`). Two distinct SQLite shims exist: the main `TestStore` (`test_store_fixture.py`, hand-maintained `_SQLITE_SCHEMA`) and `PgLikeAdapter` (`pg_like_adapter.py`).

1. **Parallel hand-maintained schema.** `_SQLITE_SCHEMA` (`test_store_fixture.py:21-470`) is a separate copy of the DDL, not generated from migrations → every migration must be hand-mirrored (the file has ~15 self-heal `ALTER`s proving recurring drift). Any column/constraint added to PG but forgotten here (or vice-versa, e.g. D2) ships untested.
2. **No CHECK constraints in SQLite** for `runs/run_steps/approvals/agents/workflows/tasks.status` (only `objectives` has inline CHECKs). An out-of-vocab status write passes tests but is rejected by PG `chk_*_status`. (`status_checks.py` is explicitly Postgres-only.)
3. **Generated columns not emulated.** `workflows.input_count/step_count` = PG `GENERATED … STORED jsonb_array_length` vs SQLite `INTEGER DEFAULT 0` (`test_store_fixture.py:251-253`). SQLite always returns `0`; a test asserting real counts is either wrong-green or trivially passing. Also: code that ever tried to INSERT these would crash only in PG (currently SELECT-only — `routes_workflows.py:127`).
4. **PG-only JSON ops never hit a DB in tests** because the owning stores fall back to in-memory dicts (`AGENTOPS_DB_URL` is sqlite, not postgres): `team_sessions` `data || %s::jsonb` and `data->>'owner'` (`teams_session_store.py:174,210`), `onboarding_sessions` `data || %s::jsonb` (`routes_onboarding.py:65,77`), `portal_catalog` `COALESCE(%s::jsonb, …)` (`session_vault.py:350-354`). The `jsonb` concat/cast/`->>` SQL is exercised only in prod.
5. **`recording_live_store.py` is 100% PG-only and its test is skipped under SQLite** (`test_recording_live_store.py:11` `skipif not postgres`): `now()`, `make_interval(secs=>?)`, multi-col `RETURNING`, `pg_advisory_xact_lock`, `ON CONFLICT DO UPDATE`. The per-tenant concurrency cap TOCTOU (`try_admit`) and idle GC (`gc_idle`) get zero CI coverage (honest skip, not false-pass — but a coverage hole).
6. **`PgLikeAdapter` is shallow** (`pg_like_adapter.py:24-35`): naive `%s`→`?`, and only strips the literal substring `" RETURNING id"`. It does NOT emulate: multi-column `RETURNING` (e.g. `store.step_started` `RETURNING id, (xmax = 0) AS inserted` `store.py:418`; `recording_live_store` `RETURNING <11 cols>`), the `xmax=0` insert-vs-conflict trick, `jsonb`/`->>`/`||`, `gen_random_uuid()`, advisory locks, `BYTEA`, `TIMESTAMPTZ`. (Main store code dodges this via `TestStore`'s own reimplementation; risk is any *other* PG-only code tested through the adapter.)
7. **`gen_random_uuid()` default not portable.** `tasks.id` PG `uuid DEFAULT gen_random_uuid()` (needs `pgcrypto`, created in `phase4b_tasks_extend.sql:24`) vs SQLite `TEXT` PK with no default → id-generation path differs; a missing `pgcrypto` extension would crash task insert only in PG.
8. **Advisory-lock serialization untested.** `migrations.apply` boot advisory lock + `invocation_singleflight` (`store.py:233`) are real concurrency guards in PG; `TestStore.invocation_singleflight` is a `yield`-only no-op → the double-execute race they prevent has no SQLite-side test.

---

## Tenant-scope gaps

- **`agent_invocations` idempotency-cache read is not tenant-scoped.** `agents/runtime.py:297` `SELECT status, output_json FROM agent_invocations WHERE invocation_id=?` returns the cached output by PK only; the `tenant_id` denormalized by `audit_core_tenant.py` for defense-in-depth is not checked. Low risk (invocation_id = hash of `run_id:task_id:attempt`, effectively unique) but the denorm column is dead on this path.
- **Audit-core denormalized `tenant_id` is write-only on several tables.** `contributions.tenant_id`, `handoff_events.tenant_id`, `agent_invocations.tenant_id` are populated but reads are run-scoped joins, not tenant-filtered → the defense-in-depth column provides no actual isolation today.
- **`artifacts` has no `tenant_id`.** Isolation relies entirely on `run_id` + the route's run-access check (`list_artifacts(run_id)`); no schema-level tenant guard (consistent with run-scoping, flagged for completeness).
- **`workflow_drafts` is owner-scoped, not tenant-scoped** (no `tenant_id`). Two tenants sharing a username space would see each other's drafts; `owner` is the only filter (`repos/workflow_drafts.py`).
- **`idempotency_keys` has no `tenant_id`** — keyed reuse is cross-tenant by construction (low risk given unique keys, noted).
- Well-scoped (no gap): `runs`, `approvals`, `audit_events` reads use the uniform `(tenant_id = ? OR NULL OR '')` predicate baked into both COUNT and page query (`store.py:list_runs/list_approvals/list_audit`); `team_sessions`/`team_chat_messages`/`recording_sessions_live` filter `tenant_id` on every read.

---

## Top-5 prioritized risks

1. **[P0] Fresh/DR-rebuild deploy crashes** — `python -m services.runtime.migrate` (the Helm pre-upgrade deploy gate) aborts on an empty DB at `UndefinedTable "workflows"` because Phase-4 indexes `workflows` before Phase-3 creates it. Existing drifted DBs survive (the documented "real deploy case"), but any clean bootstrap / disaster-recovery / new-env stand-up is blocked. Fix: create `workflows` (run Phase-3 core) before the Phase-4 tenant/session/FK migrations, or move `workflows_tenant`+`runs_workflow_fk`+`workflow_session_link` after Phase-3 in `migrate.py`.
2. **[P1] Workflow-Builder draft save crashes on a freshly-migrated prod DB** — `workflow_drafts_extend.sql` is an orphan (unwired); the repo INSERTs `owner_role/created_by/published_at` that no migration creates. Green in CI (SQLite + drifted dev DB both have the cols). Fix: wire the extend SQL into `_apply_all` (or fold the 3 columns into the base `workflow_drafts` CREATE).
3. **[P2] SQLite test path cannot catch a whole class of PG failures** — no status CHECKs, generated columns faked as `0`, and `jsonb`/`->>`/`::jsonb`/`gen_random_uuid`/advisory-lock code paths run only in prod (stores fall back to in-memory). Recommend a CI lane that runs the data-touching suite against a real Postgres (the infra is already in the kind cluster).
4. **[P2] Audit/lineage referential integrity is partial** — `contributions.invocation_id`, `evidence_refs.invocation_id`, `idempotency_keys.invocation_id` have no FK, and `agent_invocations.task_id` (TEXT) can't FK `tasks.id` (UUID) due to a type mismatch → orphaned audit rows and an unjoinable invocation↔task link.
5. **[P2] Defense-in-depth tenant columns are inert** — `tenant_id` denormalized onto `agent_invocations/contributions/handoff_events` is written but never read; the idempotency-cache read (`agents/runtime.py:297`) ignores it. Either enforce it on reads or stop advertising it as an isolation boundary.

---

**P0/P1 count: 1 P0 (fresh-DB migrate crash, reproduced) + 1 P1 (orphan workflow_drafts_extend migration → draft-create crash on fresh DB, reproduced).**
