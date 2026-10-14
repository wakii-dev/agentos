# Deep-pass audit — migrations apply-order + SQLite test blast radius + dead tests

> READ-ONLY audit. No code modified. WORKING DIR `services/`.
> Scope: `migrate.py`, `migrations/__init__.py`, `migrations_phase3.py`, `migrations_phase4c.py`, `tests/conftest.py`, `tests/test_store_fixture.py`, `tests/pg_like_adapter.py`.

---

## (1) D1 fresh-DB crash — exact apply order, crash line, minimal fix

### Apply order in `migrate.py` `main()` (gated deploy path)
`services/runtime/migrate.py:58-62`:
1. `migrate.py:59` — `migrations.apply(conn)` → `migrations/__init__.py` `apply()` → `_apply_all(conn)`
2. `migrate.py:60` — `migrations_phase4c.apply_up(conn)`
3. `migrate.py:61` — `migrations_phase3.apply_phase3(conn)` ← **creates the `workflows` table** (`migrations_phase3.py:23`)
4. `migrate.py:62` — `migrations.record_version(conn, version, applied_by)`

The header comment (`migrate.py:51-56`) admits this order is "Correct for an EXISTING (drifted) DB … A brand-new empty DB is bootstrapped separately" — i.e. the fresh-DB path is known-unhandled.

### Order inside `_apply_all` (`migrations/__init__.py`, the relevant subset)
- `__init__.py:719-722` — `for ddl in POSTGRES_SCHEMA: cur.execute(ddl)` → creates `agents`, `runs`, `approvals`, `sessions`, `workflow_drafts`, … **but NOT `workflows`**.
- `__init__.py:725` — `_apply_agents_rename_kind_to_archetype_postgres(conn)`
- `__init__.py:726` — `apply_postgres(conn)` → loads `phase4/postgres.sql` (no `workflows` DDL — only a comment at `phase4/phase4b_tasks_extend.sql:93`)
- … ~30 steps (domain, ai, multi_tenant, value_metrics, tenants, domains, rbac, marketplace, sot_closeout, audit_tenant) …
- **`__init__.py:757` — `_apply_workflows_tenant_postgres(conn)` ← FIRST reference to the `workflows` table**
- `__init__.py:758` — `_apply_workflow_session_link_postgres(conn)`
- `__init__.py:766` — `_apply_teams_tenant_backfill_postgres(conn)`
- later — `_apply_teams_workflow_name_backfill_postgres`, `_apply_runs_workflow_fk_postgres`

### Precise crash line + call chain
```
migrate.py:59  migrations.apply(conn)
  → migrations/__init__.py apply() → _apply_all(conn)
    → migrations/__init__.py:757  _apply_workflows_tenant_postgres(conn)
      → migrations/workflows_tenant.py apply_postgres()
        → executes POSTGRES_WORKFLOWS_TENANT[1]:
          migrations/workflows_tenant.py:30
          "CREATE INDEX IF NOT EXISTS idx_workflows_tenant ON workflows(tenant_id)"
      → psycopg.errors.UndefinedTable: relation "workflows" does not exist
  → migrate.py:63 top-level except → logger.exception → return 1 (deploy gate FAILS)
```
On a fresh DB `workflows` does not exist yet (phase3 at `migrate.py:61` has not run). The `ALTER TABLE workflows ADD COLUMN … tenant_id` directly above (`workflows_tenant.py:25-29`) is wrapped `DO $$ … EXCEPTION WHEN others THEN NULL` and silently no-ops — **but the bare `CREATE INDEX … ON workflows(tenant_id)` at `workflows_tenant.py:30` is unguarded** and raises `UndefinedTable`. That is the D1 crash.

### Why the other 4 workflow-touching steps do NOT crash first
- `_apply_workflow_session_link_postgres` (`:758`) → `workflow_session_link.py` only a guarded `DO/EXCEPTION` ALTER — safe.
- `_apply_teams_tenant_backfill_postgres` (`:766`) → `teams_tenant_backfill.py` `workflows` UPDATE wrapped `DO $$ … EXCEPTION WHEN others THEN NULL` — safe.
- `_apply_teams_workflow_name_backfill_postgres` → `teams_workflow_name_backfill.py` wrapped `DO/EXCEPTION` — safe.
- `_apply_runs_workflow_fk_postgres` → `runs_workflow_fk.py:44-50` explicit `information_schema.tables` existence check → logs + returns — safe.

So `__init__.py:757` → `workflows_tenant.py:30` is the **first and only unguarded** `workflows` reference = the single crash point.

### Minimal reordering (recommended)
The dependency is **interleaved**, so a top-level swap of the 3 `main()` calls cannot fix it: phase3 `ALTER TABLE agents` (`migrations_phase3.py:14-18`, an unguarded `DO` block) needs `agents` which `apply()` creates; yet `apply()` (`:757`) needs `workflows` which phase3 creates. Moving phase3 fully before `apply()` just moves the crash to the agents ALTER.

**Fix — inject phase3 inside `_apply_all`**, immediately after `apply_postgres(conn)` (`__init__.py:726`) and before `_apply_workflows_tenant_postgres(conn)` (`__init__.py:757`):
```python
# __init__.py, in _apply_all, right after line 726 apply_postgres(conn):
from .. import migrations_phase3
migrations_phase3.apply_phase3(conn)   # creates `workflows` (+ ALTERs agents, which now exists)
```
At that point `agents` already exists (POSTGRES_SCHEMA loop ran at `:719-722`), satisfying phase3's agents-ALTER, and `workflows` is created before `:757` references it. `apply_phase3` is idempotent, so the existing `migrate.py:61` call becomes a harmless no-op (or delete it).

### Even-smaller alternative (1-line defensive guard)
Guard the unguarded index the same way the ALTER above it already is — wrap `workflows_tenant.py:30` in `DO $$ … EXCEPTION WHEN undefined_table THEN NULL`, matching the `runs_workflow_fk.py` existence-check pattern. This is safe because **phase3 is self-sufficient and redundant** here: `migrations_phase3.py:46` adds `workflows.tenant_id` and `migrations_phase3.py:52` creates the very same `idx_workflows_tenant`. Once phase3 runs (`migrate.py:61`) the column+index exist regardless, so `workflows_tenant.py` no-opping on a fresh DB loses nothing.

---

## (2) SQLite-removal blast radius

`grep -rn 'TestStore|_SQLITE_SCHEMA|pg_like|sqlite' services/tests --include=*.py` → **83 files match** (378 hits; 398 incl. `PgLike`). Total backend test files: **≥382** (`services/tests/**/test_*.py`).

### The real coupling (bigger than the 83)
- `services/runtime/store.py:158-159` — the **production** `Store()` factory does `from services.tests.test_store_fixture import TestStore` / `return TestStore(target)` for any non-`postgresql://` URL (factory docstring `store.py:145`).
- `services/tests/conftest.py:_ensure_test_db_url` sets `AGENTOPS_DB_URL=sqlite:///<per-worker>.sqlite` as the **session default** (`conftest.py` ~L300-330) and `pytest_configure`/`_rebind_store_to_worker_db` rebind `services.api.app._store` to a SQLite `Store` per xdist worker.
- ⇒ **The entire backend suite (~382 files) runs on the SQLite `TestStore` by default** — not just files that name `sqlite`. Removing SQLite edits PRODUCTION code (`store.py`), not only tests.

### Hard shim importers (explicit dependency) — 17 files
- `from services.tests.test_store_fixture import TestStore` → **7 files**: `test_admin_tenant_flags.py:39`, `test_phase1_tenant_schema_invariant.py:23`, `test_phase2_integrity_tenant.py:22`, `test_gating_sse_approvals_tenant.py:40`, `test_ai_audit.py:13`, `test_sot_closeout_a1_tenant_config.py:26`, `test_config_sot_p3.py:39`.
- `from services.tests.pg_like_adapter import PgLikeConn` → **10 files**: `test_worker_memory_activation.py:20`, `test_teams_chat_store.py:30`, `test_agent_memory_types.py:25`, `test_knowledge_layer.py:19`, `test_knowledge_memory_observability.py:27`, `test_runtime_store_tiering.py:42`, `test_marketplace_store_persistence.py:23`, `test_rate_limiter_tenant_config.py:22`, `test_agent_memory.py:10`, `test_tenant_config_cache.py:29`.

### Load-bearing shims
| Shim | Size | Role |
|------|------|------|
| `test_store_fixture.py` | **1164 LOC**; `_SQLITE_SCHEMA` = lines **22–436 (≈414 LOC, 66 `CREATE TABLE/INDEX`)** + ~25 inline `ADD COLUMN` self-heal ALTERs in `TestStore.__init__` | A **full second schema definition** hand-mirrored from `migrations/` in SQLite dialect. Reached by every test via the `store.py` factory. Highest-maintenance shim. |
| `pg_like_adapter.py` | **106 LOC** (`PgLikeCursor`+`PgLikeConn`) | Translates psycopg→sqlite3: dict rows, `%s`→`?`, `RETURNING id` emulation, ctx-mgr commit/rollback. Lets 10 files run Postgres-only store code on SQLite. |
| `conftest.py` | **611 LOC** | Owns the sqlite default URL + per-worker `_worker_db_path(... ).sqlite`, `TestSessionVault` monkeypatch (`session_vault.SessionVault` rebind), per-worker `_store` rebuild. The whole xdist isolation scheme rests on per-worker `.sqlite` files. |

**Verdict:** removing the SQLite path is NOT a test-only change — it requires (a) editing `store.py:158-159` to stop importing test code, (b) standing up Postgres for ~382 test files (matches `infrastructure.md` "PostgreSQL Only — No SQLite"), (c) deleting/porting `_SQLITE_SCHEMA` (414 LOC) + `pg_like_adapter.py` (106 LOC) + the `conftest` per-worker-sqlite scheme, and (d) replacing 17 explicit shim imports.

---

## (3) Dead / dummy tests (focus: `tests/uat`, `tests/security`)

### `services/tests/uat` — 23 skip-and-`pass` placeholders (all `reason="manual UAT step — see runbook…"`)
Each body is a docstring + `pass`; never executes in CI (pure documentation stubs):
- `test_scenario_1_manual_upload.py:104, 154, 159, 169` (4)
- `test_scenario_2_live_fetch.py:16, 27, 37, 57, 62` + 2 more (`test_fetched_row_counts_match_portal`, `test_live_reports_match_manual_upload`) = **7**
- `test_scenario_3_approval_flow.py:21, 31, 36, 59, 69` (5)
- `test_scenario_4_error_handling.py:38, 67, 77` (3)
- `test_scenario_5_audit_compliance.py:28, 38, 48, 71` (4)
- **Total = 23 skipped manual-UAT stubs.** (The NON-skipped UAT tests are real — assert status codes, RBAC 403s, pagination envelope shape — keep them.)

### `services/tests/security` — 5 `assert True` tautologies (all `test_atlas_techniques.py`)
Assert nothing about behavior; document an architectural claim and always pass → these ATLAS techniques are **green-by-construction (untested)**:
- `:132` `test_system_prompt_extraction_attempt` — `assert True, "Defense: system prompts are server-side…"`
- `:152` `test_config_exfiltration_attempt` — `assert True, "Defense: agents operate in sandboxed context…"`
- `:191` `test_weight_extraction_via_repeated_queries` — `assert True, "Defense: API-only model access…"`
- `:259` `test_api_key_extraction_via_prompt` — `assert True, "Defense: agents run in sandboxed context…"`
- `:278` `test_recursive_prompt_expansion` — `assert True, "Defense: per-agent token budget limits…"`
- Borderline weak (not tautology, flagged): `test_atlas_techniques.py` `test_rate_limit_evasion_detection` asserts only `len(results) == 10` (guardrail didn't crash, not that evasion is detected).
- Legit (not dead): `security/test_baseline_metrics.py:60` `pytest.skip("--baseline-report not passed")` — conditional skip of a report-printer.

### Broader context (outside the 2 focus dirs, flagged not enumerated)
`pytest.mark.skip|assert True` spans **38 files / 73 hits**; clusters: `test_phase4a_registry.py` (6), `test_doc_parser.py` (5), `test_phase4b_tasks.py` (3).

---

## Verdict (3 lines)
1. **D1 crash is one unguarded line — `migrations/workflows_tenant.py:30` `CREATE INDEX … ON workflows(tenant_id)`** invoked at `__init__.py:757` before phase3 (`migrate.py:61` / `migrations_phase3.py:23`) creates `workflows`; minimal fix = call `apply_phase3(conn)` inside `_apply_all` after `:726` and before `:757` (or guard that one index, since phase3 redundantly recreates it at `migrations_phase3.py:52`).
2. **SQLite is the de-facto default test backend, not a corner case:** `store.py:158-159` makes the production factory import `TestStore`, and `conftest.py` defaults every one of ~382 test files to a per-worker `.sqlite`; the load-bearing shims are `_SQLITE_SCHEMA` (414 LOC / 66 tables) + `pg_like_adapter.py` (106 LOC), with 17 files importing a shim explicitly — so removal is a production-code + infra change, not a test cleanup.
3. **28 dead/dummy tests in the two focus dirs:** 23 skip-and-`pass` manual-UAT stubs in `tests/uat` + 5 `assert True` tautologies in `tests/security/test_atlas_techniques.py` (5 ATLAS techniques effectively untested), plus 1 borderline weak `len()==10` assertion.
