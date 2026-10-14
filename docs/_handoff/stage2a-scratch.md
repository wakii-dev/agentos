# Stage 2a — PG-only harness (scratch / memory)

## Goal
Convert backend test harness SQLite → PostgreSQL-ONLY. Build PG harness infra,
delete SQLite shims, get ANCHOR SET green on real PG, produce full-suite failure map.

## PG access
- port-forward localhost:5433
- PW=$(kubectl get secret postgres-postgresql -n ho-agentops-infra -o jsonpath='{.data.postgres-password}' | base64 -d)
- Admin DSN: postgresql://postgres:$PW@localhost:5433/postgres
- SAFETY: unique throwaway DBs agentops_test_<worker>_<uuid8>, DROP at end. NEVER touch live 'agentops'.

## Anchor set (must go green on PG, run -n0)
- services/tests/test_store.py
- test_phase3_crud.py
- test_phase4b_tasks.py
- test_phase4a_registry.py
- test_multi_tenant_isolation.py
- test_run_start_binding.py
- test_start_run_session_required.py

## Key findings (READ)
- conftest.py: _ensure_test_db_url() forces sqlite:///... per worker; TestSessionVault monkeypatch at import; isolation fixtures: _restore_db_url_env, _clear_sot_cache, _reset_sot_singletons (SoT modules+agent+tool registry), _restore_operations_registry; xdist rebind in _rebind_store_to_worker_db + pytest_configure. ALL isolation must be preserved.
- store.py Store() factory line ~145: postgresql:// → PgStore; else `from services.tests.test_store_fixture import TestStore`. PgStore.__init__ runs migrations.apply(c).
- db_pool.py: pooled_connection, PG-only, direct-connect fallback. Fine as-is.
- test_store_fixture.py: TestStore (sqlite) + _SQLITE_SCHEMA — DELETE class+schema. Check for non-sqlite shared exports (none obvious — file is ONLY TestStore+schema).

## Importers that WILL break (→ failure map, do NOT fix this stage)
test_store_fixture import TestStore: test_admin_tenant_flags, test_phase1_tenant_schema_invariant,
  test_phase2_integrity_tenant, test_gating_sse_approvals_tenant, test_ai_audit,
  test_sot_closeout_a1_tenant_config, test_config_sot_p3
pg_like_adapter import PgLikeConn: test_worker_memory_activation, test_teams_chat_store,
  test_agent_memory_types, test_knowledge_layer, test_knowledge_memory_observability,
  test_runtime_store_tiering, test_marketplace_store_persistence, test_rate_limiter_tenant_config,
  test_agent_memory, test_tenant_config_cache
  + PROD-ish: services/runtime/ai/eval/run_retrieval_eval.py (lazy import inside fn) — residual ref [P2]

## Existing PG patterns to mirror
- test_migrate_fresh_db_pg.py ALREADY creates throwaway PG DBs (gated AGENTOPS_TEST_PG_URL). Mirror its provisioning.
- AGENTOPS_TEST_PG_URL already used by: test_mre_risk_gating, test_migration_advisory_lock,
  test_migration_pg_integration, test_migrate_fresh_db_pg, test_migrate_entrypoint, test_migration_archetype_rename

## VERIFIED
- PG 16.4 reachable localhost:5433. DBs: agentops(LIVE-AVOID), agentops_test, keycloak, postgres, temporal, temporal_visibility.
- migrations.apply(conn) ALONE is self-sufficient (creates workflows+tasks via D1/D2). Chain = apply + phase4c.apply_up + phase3.apply_phase3 (idempotent).
- migrate seeds: portal_catalog, tenants, domains+nist+tenant_domains+redaction, departments+tool_catalog+agent_archetypes, rbac_permissions. App boot seeds workflows (seed_workflow_templates + AC-4). agents table NOT seeded (registry in-memory).
- multi_tenant.py creates tenant_config + tenant_cost_ledger (so test_multi_tenant tables exist post-migrate).
- config.get_vault_key() EXISTS (re-export from config_infra). Real SessionVault requires AGENTOPS_VAULT_KEY or SystemExit.
- app.py:71 _db_target=get_db_url() or raise SystemExit; _store=Store(_db_target) at import. So AGENTOPS_DB_URL must be set+migrated BEFORE app import (workers: pytest_configure runs before collection → OK).
- is_test_mode() True under pytest even w/ PG url → SoT select_backend uses pg_factory (SoT now on PG). Embrace (production-like).
- advisory lock in migrations.apply is per-DATABASE → no cross-worker contention (each worker own DB).

## DESIGN
- conftest: import-time require AGENTOPS_TEST_PG_URL (clear error) + set AGENTOPS_VAULT_KEY + AI defaults.
- pytest_configure: skip on xdist controller; else provision agentops_test_<worker>_<uuid8>, run migrate chain ONCE, set AGENTOPS_DB_URL, snapshot truncate set, rebind app._store.
- autouse _truncate_pg_tables: TRUNCATE transactional allowlist (∩ existing) RESTART IDENTITY CASCADE before each test. PRESERVE seeded ref tables.
- pg_store fixture = Store(get_db_url()).
- pytest_unconfigure: close pools, terminate backends, DROP worker DB.
- PRESERVE all isolation fixtures (sot cache, sot singletons, agent/tool registry, ops registry, auto_approve_governance, temporal_env).
- Remove TestSessionVault monkeypatch → real SessionVault.

## Anchor edits
- test_store.py: Store(tmp_path/sqlite) → pg_store fixture
- test_phase3_crud.py: drop mp.setenv AGENTOPS_DB_URL sqlite
- test_phase4b_tasks.py: store fixture→PG; INSERT OR IGNORE→ON CONFLICT; PRAGMA/FK test rewrite
- test_phase4a_registry.py: INSERT OR REPLACE→ON CONFLICT
- test_multi_tenant_isolation.py: tenant_store + raw sqlite3 → psycopg/PG
- test_run_start_binding.py: NO CHANGE (fakes)
- test_start_run_session_required.py: drop sqlite override

## Progress
- [ ] Read config.py, session_vault.py, migrations modules, anchor tests, _store_base, app store binding
- [ ] config: add get_test_pg_url + vault key
- [ ] conftest: PG throwaway provisioning + truncate isolation
- [ ] store.py PG-only
- [ ] delete shims
- [ ] anchor green
- [ ] full-suite failure map
- [ ] SDD section
