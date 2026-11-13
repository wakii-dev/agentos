# teach-recorded-workflow-e2e — Stage 0 · S0-B (T-1, DDL §D-14)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted)

## Files changed

| File | Change |
|---|---|
| `services/runtime/migrations/_status_vocab.py` | `edge_jobs.kind` ⊕ `replay_test`, `session_probe`, `open_login`; new vocab for 5 tables (below) |
| `services/runtime/migrations/_steps_platform.py` | new `_apply_teach_recorded_workflow_postgres(conn)`, called at the end of `_apply_device_layer_postgres` (already in `_apply_all`; `__init__.py` untouched, apply-order snapshot unchanged) |
| `services/runtime/migrations/_tenant_rls.py` | **new** — `tenant_rls_statements(table)`: the `<table>_tenant` policy pair (same shape as guard/intent/kb, declarative per TD-0437) |
| `services/runtime/migrations/{workflow_param_sets,edge_test_replays,device_session_probes,notify_recipients,run_summaries,teach_session_events}.py` | **new** — one table each, `STATEMENTS` + `apply_postgres(conn)` |
| `services/runtime/migrations/edge_jobs_teach_kinds.py` | **new** — edge_jobs widening (kind CHECK DROP/ADD from vocab, nullable run_id, profile/test_replay_id/probe_id, linkage CHECK) |
| `services/tests/test_teach_recorded_migrations.py` | **new** — 28 tests |

`_core_ddl_workforce.py` NOT touched: `edge_jobs` DDL lives in `_core_ddl_edge.py` (not mine), so the alter is a new module.

Apply order inside the step: `edge_test_replays` → `device_session_probes` → `edge_jobs_teach_kinds` → `workflow_param_sets` → `notify_recipients` → `run_summaries` → `teach_session_events`.

## DDL per table (all `IF NOT EXISTS`, `tenant_id TEXT NOT NULL`, TIMESTAMPTZ, RLS ENABLE + policy `<table>_tenant` on `app.tenant`)

**workflow_param_sets** — `param_set_id TEXT PK ('wps_'+16hex)`, `tenant_id`, `workflow_id TEXT NOT NULL FK workflows(id)`, `step_id TEXT NOT NULL` (map node id), `rows JSONB NOT NULL DEFAULT '[]'` (CHECK `chk_workflow_param_sets_rows_array`: must be array), `login_policy TEXT NOT NULL DEFAULT 'fresh'` (`chk_workflow_param_sets_login`: fresh|shared), `status TEXT NOT NULL DEFAULT 'active'` (`chk_workflow_param_sets_status`: active|archived), `created_by NOT NULL`, `created_at`, `updated_by NULL`, `updated_at NOT NULL DEFAULT NOW()`. Partial UNIQUE `uq_workflow_param_sets_active_step (tenant_id, workflow_id, step_id) WHERE status='active'`. Edit = archive old + insert new.

**edge_test_replays** — `test_replay_id TEXT PK ('etr_')`, `tenant_id`, `teach_session_id NOT NULL`, `step_key NOT NULL`, `recording_id TEXT NOT NULL` (**no FK** — evidence outlives the recording), `recording_version INTEGER NOT NULL`, `params JSONB NOT NULL DEFAULT '{}'`, `verdict NOT NULL DEFAULT 'pending'` (`chk_edge_test_replays_verdict`: pending|pass|fail|error), `fail_reason`, `step_results JSONB NOT NULL DEFAULT '[]'`, `object_key`, `diff JSONB`, `job_id FK edge_jobs(job_id) NULL`, `device_id FK edge_devices NULL`, `created_by NOT NULL`, `created_at`, `finished_at`. Never deleted.

**device_session_probes** — `probe_id TEXT PK ('dsp_')`, `tenant_id`, `device_id NOT NULL FK edge_devices`, `origin NOT NULL`, `profile_key TEXT NOT NULL DEFAULT ''` ('' = default profile, so the de-dup key has no NULL), `profile_mode NOT NULL DEFAULT 'default'` (`chk_device_session_probes_profile`: default|isolated), `workflow_id FK workflows NULL` (NULL = manual), `firing_at NULL`, `result NOT NULL DEFAULT 'pending'` (`chk_device_session_probes_result`: pending|ok|login_required|offline|error), `job_id FK edge_jobs NULL`, `notified_at`, `created_at`. **Partial UNIQUE** `uq_device_session_probes_firing (tenant_id, workflow_id, firing_at, origin, profile_key) WHERE workflow_id IS NOT NULL AND firing_at IS NOT NULL` → use `ON CONFLICT … DO NOTHING/UPDATE` for idempotent probe+notify.

**notify_recipients** — `id BIGSERIAL PK` (surrogate; D-14 lists none), `tenant_id`, `workflow_id NOT NULL FK workflows`, `step_id NOT NULL`, `email NOT NULL`, `role NOT NULL DEFAULT 'extra'` (`chk_notify_recipients_role`: owner|extra), `status NOT NULL DEFAULT 'active'` (`chk_notify_recipients_status`: active|removed), `added_by NOT NULL`, `added_at`, `removed_by`, `removed_at`. Partial UNIQUE `uq_notify_recipients_active (tenant_id, workflow_id, step_id, lower(email)) WHERE status='active'`.

**run_summaries** — `run_id TEXT PK FK runs(run_id)`, `tenant_id`, `numbers JSONB NOT NULL DEFAULT '{}'`, `narrative TEXT NULL`, `narrative_status NOT NULL DEFAULT 'none'` (`chk_run_summaries_narrative`: verified|held|none), `object_keys JSONB NOT NULL DEFAULT '[]'`, `created_at`. CHECK `chk_run_summaries_narrative_held`: `narrative_status='verified' OR narrative IS NULL` (unverified text is never stored).

**teach_session_events** — `tenant_id`, `teach_session_id NOT NULL`, `seq BIGINT NOT NULL` (`chk_teach_session_events_seq`: > 0), `kind TEXT NOT NULL` (open set, no CHECK — like `human_tasks.task_type`), `payload JSONB NOT NULL DEFAULT '{}'` (producer redacts), `created_at`; **PK (teach_session_id, seq)**; index on `created_at` for the 30-day cleanup job (spec says retention delete — a transport log, documented as such).

**edge_jobs (existing, altered)** — T-4 depends on this:
- `kind` CHECK `chk_edge_jobs_kind` re-rendered from vocab (DROP IF EXISTS + ADD, `run_awaiting_login` pattern): + `replay_test`, `session_probe`, `open_login`.
- `run_id` → **NULLABLE** (`ALTER COLUMN run_id DROP NOT NULL`). `UNIQUE (run_id, step_id)` kept (NULL run rows not constrained). `step_id` stays NOT NULL — T-4 must set it (e.g. the `step_key` for replay_test; any stable key for probes).
- `profile JSONB NULL` — `{"mode": "default"|"isolated", "key": "<sha256 hex>"}` (no DB-side shape check; validate against `edge-job.schema.json`).
- `test_replay_id TEXT NULL FK edge_test_replays(test_replay_id)`, `probe_id TEXT NULL FK device_session_probes(probe_id)`; partial indexes `idx_edge_jobs_test_replay`, `idx_edge_jobs_probe`.
- **`chk_edge_jobs_linkage`** (per kind): `replay_test` ⇒ test_replay_id set, run_id & probe_id NULL · `session_probe` ⇒ probe_id set, run_id & test_replay_id NULL · `open_login` ⇒ exactly one of probe_id / run_id, test_replay_id NULL · every other kind ⇒ run_id set, test_replay_id & probe_id NULL.

## Tests (PG 5434, `-n 0`, worker `teach_s0b`)

- `test_teach_recorded_migrations.py`: **28 passed** (columns+policy ×6, CHECK⇔vocab, 11 out-of-vocab refusals, unknown kind, linkage 5 good + 8 bad, FK, 4 uniqueness, apply-twice signature unchanged + single FK, legacy narrow-CHECK/NOT-NULL DB converges).
- Existing: `test_migration_registry_split` (incl. fresh migrate + re-apply idempotent + second full migrate unchanged), `test_s26a_migrations_pg` (every VOCAB table exists), `test_migration_pg_integration`, `test_run_status_contract`, `test_migration_index_status_logic`, `test_device_write_approvals` → **92 passed**; `test_de_job_lifecycle`, `test_de_dispatch_byot`, `test_de_channel_seq`, `test_de_gateway_contract`, `test_de_schedule_and_pack`, `test_de_recordings` + registry split → **122 passed**.
- `ruff check` on all my files: clean (2 pre-existing findings in `_apply_guard.py` / `kb_entity_layer.py`, not mine).
- Context7: n/a (no library API; psycopg/PG DDL only — `unverified` not needed).

## Decisions

- AD-S0B-1: registration via the existing `_apply_device_layer_postgres` step (no `__init__.py` edit, apply-order snapshot unchanged).
- AD-S0B-2: run-less jobs = nullable `run_id` + explicit link columns + named per-kind CHECK (fail-loud), not a fake `runs` row.
- AD-S0B-3: RLS = declarative policy (TD-0437 posture, not FORCE); stores must filter `WHERE tenant_id`.
- AD-S0B-4: no FK on `edge_test_replays.recording_id` / `teach_session_id` (evidence never deleted; `teach_step_recordings` precedent for session id).

## REQUESTS TO OTHER OWNERS (T-4 / devices)

1. `services/runtime/devices/jobs.py::JOB_KIND_VALUES` still lists 5 kinds — add the 3 new kinds (it mirrors the DDL CHECK + `edge-job.schema.json`).
2. `devices/jobs_transitions.run_ended_sql/live_run_sql` join `runs` on `edge_jobs.run_id`: a run-less job (NULL run_id) is treated as live (NOT EXISTS ⇒ true) — correct, but any reconciler/`settle_ended`/signal path that assumes a run must branch on kind.
3. `activities/edge_dispatch.py` kind→level map (line ~116) has no entry for the new kinds.

## Debt (for the orchestrator to ledger)

- P3: `_tenant_rls.tenant_rls_statements` duplicates the inline `_rls_ddl` loops in `guard_tables.py`, `intent_gateway.py`, `kb_entity_layer.py`, `knowledge_policy_kb_tables.py` — fold them onto the helper when next touched.
- P3: `chk_edge_jobs_kind` / `chk_edge_jobs_linkage` DROP+ADD on every migrate (takes ACCESS EXCLUSIVE on `edge_jobs` briefly, same as `run_awaiting_login` on `runs`) — could be guarded by a `pg_get_constraintdef` comparison.
