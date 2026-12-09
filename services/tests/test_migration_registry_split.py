"""Characterization tests for the migration REGISTRY (MR394 Stage 11 split).

``services/runtime/migrations/__init__.py`` was 1,111 LOC — the base DDL list, ~52
step wrappers, the advisory-locked runner and the ordered pipeline in one file. It is
now a bounded registry:

  * ``base_schema.POSTGRES_SCHEMA`` — ordered base DDL statements
  * ``_steps_core`` / ``_steps_platform`` — the idempotent step wrappers
  * ``__init__`` — ``apply`` (advisory-locked runner), ``record_version`` (deploy
    ledger) and ``_apply_all`` (single source of truth for the applied ORDER)

These tests pin what MUST NOT drift across that split, and after it:

  1. the applied ORDER and the step identities (structural snapshot),
  2. the base DDL statement list (count + per-statement idempotency guard),
  3. the historical import surface every caller uses,
  4. the ``apply`` → ``_apply_all`` indirection tests rely on,
  5. the per-file LOC budget,
  6. against REAL PostgreSQL: a fresh migrate is repeatable and re-running the
     registry leaves the schema byte-identical (idempotency), and a database that is
     already migrated is not modified.

The PostgreSQL cases follow the same contract as ``test_migrate_entrypoint.py``: they
run only when ``AGENTOPS_TEST_PG_URL`` is set, against a uniquely-named throwaway
database that is dropped in teardown. No shared database is ever mutated.
"""
from __future__ import annotations

import ast
import inspect
import os
import pathlib
import uuid

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")

_MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parents[1] / "runtime" / "migrations"

# ── The applied order, as a deliberate snapshot ────────────────────────────────
# Every name below is a step invoked from ``_apply_all``, in source order. This is
# the registry's contract: adding a migration means appending here ON PURPOSE; a
# reorder or a rename shows up as a diff instead of as a silent boot-order change.
# v3 note: T-33 replaced the v2 history steps with ONE owner, ``agentos_core`` (it runs
# FIRST so every later step can FK to workers/runs/workflows), and DELETED the 11
# reconciliation steps that only existed to repair a long-lived v2 database (the column
# rename, the DROP COLUMN, the conditional FK, the tenant backfills, the NOT VALID
# CHECK widening, the duplicate-index dedup). A fresh AgentOS database is created with
# the final names, so those steps have nothing to do — see migrations/agentos_core.
_EXPECTED_APPLY_ORDER = [
    "_apply_agentos_core_postgres",
    "apply_postgres",
    "_apply_domain_schema_postgres",
    "_apply_domain_tax_reconciliation_postgres",
    "_apply_domain_fx_reconciliation_postgres",
    "_apply_domain_fx_reconciliation_results_postgres",
    "_apply_qa_scores_postgres",
    "_apply_domain_role_sandbox_postgres",
    "_apply_multi_tenant_postgres",
    "_apply_human_tasks_postgres",
    "_apply_persistence_migration_postgres",
    "_apply_value_metrics_postgres",
    "_apply_cross_domain_orchestration_postgres",
    "_apply_flow_diagnosis_goals_postgres",
    "_apply_knowledge_layer_postgres",
    "_apply_kb_entity_layer_postgres",
    "_apply_worker_memory_postgres",
    "_apply_skill_type_proposals_postgres",
    "_apply_domain_pack_review_postgres",
    "_apply_tenants_postgres",
    "_apply_domains_postgres",
    "_apply_user_domain_assignments_postgres",
    "_apply_rbac_permissions_postgres",
    "_apply_marketplace_postgres",
    "_apply_sot_closeout_postgres",
    "_apply_audit_tenant_postgres",
    "_apply_workflow_session_link_postgres",
    "_apply_workflow_presentation",
    "_apply_v2_upload_objects",
    "_apply_tasks_tenant_postgres",
    "_apply_teams_tenant_backfill_postgres",
    "_apply_teams_workflow_name_backfill_postgres",
    "_apply_policy_decisions_tenant_postgres",
    "_apply_approvals_tenant_postgres",
    "_apply_approvals_quorum_postgres",
    "_apply_analytics_tenant_postgres",
    "_apply_audit_core_tenant_postgres",
    "_apply_approvals_pending_unique_postgres",
    "_apply_approvals_signal_state_postgres",
    "_apply_team_chat_messages_postgres",
    "_apply_recording_sessions_live_postgres",
    "_apply_recording_sessions_live_owner_pod_postgres",
    "_apply_index_hygiene_postgres",
    "_apply_user_notification_prefs_postgres",
    "_apply_workflow_session_bindings_postgres",
    "_apply_sessions_target_source_postgres",
    "_apply_sessions_observed_auth_gate_postgres",
    "_apply_sessions_last_probe_alive_postgres",
    "_apply_portal_catalog_tenant",
    "_apply_portal_catalog_source_system_lowercase",
    "_apply_session_remediations_postgres",
    "_apply_session_remediations_legacy_reconcile_postgres",
    "_apply_sessions_policy_backfill",
    "_apply_reconciliation_projections",
    "_apply_unverified_resolutions",
    "_apply_domain_period_dataset",
    "_apply_dataset_completeness",
    "_apply_guard_tables_postgres",
    "_apply_platform_feedback_postgres",  # spec platform-feedback T-2
    # kb-v2-port T-2 (R-26): the v2 KB schema waves, in v2 order, appended LAST.
    "_apply_kb_shorthand_postgres",
    "_apply_kb_feedback_wave_postgres",
    "_apply_kb_quality_wave2_postgres",
    "_apply_kb_harness_hardening_postgres",
    "_apply_kb_table_postgres",
    "_apply_kb_intent_folded_postgres",
    "_apply_kb_governance_wave3_postgres",
    "_apply_kb_governance_wave4_postgres",
    "_apply_kb_faq_delete_wave4_postgres",
    "_apply_kb_shorthand_group_postgres",
    "_apply_kb_category_wave4_postgres",
    "_apply_kb_chunk_status_postgres",
    "_apply_kb_chunk_title_postgres",  # #2967 B10
    "_apply_kb_retire_status_postgres",
]

# Names the rest of the codebase imports from the package (runtime bootstrap,
# services/runtime/migrate.py, tests, scripts). The split must keep all of them.
_PUBLIC_SURFACE = ("POSTGRES_SCHEMA", "apply", "apply_postgres", "record_version",
                   "_apply_all", "_MIGRATION_ADVISORY_LOCK")


def _apply_all_step_order() -> list[str]:
    """Source-ordered names called directly by ``_apply_all`` that are registry steps."""
    from services.runtime import migrations

    tree = ast.parse(inspect.getsource(migrations._apply_all).lstrip())
    calls: list[tuple[int, str]] = []
    for node in ast.walk(tree.body[0]):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            calls.append((node.lineno * 10_000 + node.col_offset, node.func.id))
    calls.sort()
    keep = set(_EXPECTED_APPLY_ORDER)
    return [name for _pos, name in calls if name in keep]


# ──────────────────────────── 1. order + identities ───────────────────────────

def test_apply_all_step_order_matches_snapshot():
    """The pipeline invokes exactly these steps, in exactly this order."""
    assert _apply_all_step_order() == _EXPECTED_APPLY_ORDER


def test_every_snapshot_step_is_a_callable_on_the_package():
    """Each step name resolves on the package facade (no dangling call, no rename)."""
    from services.runtime import migrations

    for name in _EXPECTED_APPLY_ORDER:
        fn = getattr(migrations, name, None)
        assert callable(fn), f"{name} is not resolvable/callable on the migrations package"
        params = list(inspect.signature(fn).parameters)
        assert params[:1] == ["conn"], f"{name} must take a connection as its first argument"


def test_step_names_are_unique_and_core_schema_runs_first():
    """No duplicate step, and the ONE DDL owner runs before everything else.

    v2 had to sequence a column rename ahead of the phase-4 SQL that indexed the
    renamed column. v3 has no rename: instead ``agentos_core`` creates the whole
    digital-workforce schema FIRST, so every later step can reference
    ``workers(worker_id)`` / ``runs(run_id)`` / ``workflows(id)`` as a foreign key.
    """
    order = _apply_all_step_order()
    assert len(order) == len(set(order)), "a step is invoked twice in _apply_all"
    assert order[0] == "_apply_agentos_core_postgres"
    assert order.index("_apply_agentos_core_postgres") < order.index("apply_postgres")


def test_ordering_invariants_that_boot_depends_on():
    """Relative-order invariants documented at the call sites."""
    order = _apply_all_step_order()
    pos = {name: i for i, name in enumerate(order)}
    # the ONE DDL owner first — every later FK target exists by then
    assert pos["_apply_agentos_core_postgres"] == 0
    # domains own the FK target for user_domain_assignments
    assert pos["_apply_domains_postgres"] < pos["_apply_user_domain_assignments_postgres"]
    # hygiene runs last: every table it touches must already exist
    assert pos["_apply_index_hygiene_postgres"] > pos["_apply_marketplace_postgres"]
    # v2's runs_tenant_backfill / status_checks / departments_longchau_cleanup steps are
    # GONE (T-33): runs.tenant_id is stamped at creation, CHECKs are declared inline from
    # _status_vocab, and v3 never seeds the row the cleanup deleted.
    for retired in ("_apply_runs_tenant_backfill_postgres", "_apply_status_checks_postgres",
                    "_apply_departments_longchau_cleanup_postgres",
                    "_apply_runs_workflow_fk_postgres", "_apply_run_steps_unique_postgres",
                    "_apply_run_steps_io_log_postgres", "_apply_workflows_tenant_postgres",
                    # TD-0386: audit-core FKs are declared by their owning DDL now.
                    "_apply_audit_core_fk_postgres"):
        assert retired not in pos, f"{retired} came back — v3 creates the final schema"


# ──────────────────────────── 2. base DDL statement list ──────────────────────

def test_base_schema_is_ordered_list_of_str_and_starts_with_the_deploy_ledger():
    from services.runtime import migrations

    schema = migrations.POSTGRES_SCHEMA
    assert isinstance(schema, list) and schema, "POSTGRES_SCHEMA must be a non-empty list"
    assert all(isinstance(s, str) for s in schema)
    assert "CREATE TABLE IF NOT EXISTS schema_migrations" in schema[0]
    # Applied first by _apply_all, before any step wrapper.
    body = inspect.getsource(migrations._apply_all)
    assert "for ddl in POSTGRES_SCHEMA" in body


def test_every_base_statement_is_idempotency_guarded():
    """Characterizes the idempotency guarantee: re-running the base list on an
    already-migrated DB must be a no-op, so every statement carries a guard."""
    from services.runtime import migrations

    # "WHERE NOT EXISTS" / "IS DISTINCT FROM" joined the list when portal_catalog
    # became per-tenant (TD-0140): its PRIMARY KEY widened to (tenant_id,
    # source_system), so an ON CONFLICT naming source_system alone no longer matches
    # any constraint and fails EVERY boot. The property under test is unchanged —
    # re-running the statement must be a no-op — only the mechanism differs.
    guards = ("IF NOT EXISTS", "ON CONFLICT", "DO $$", "IF EXISTS",
              "WHERE NOT EXISTS", "IS DISTINCT FROM")
    unguarded = [s.strip()[:80] for s in migrations.POSTGRES_SCHEMA
                 if not any(g in s for g in guards)]
    assert unguarded == [], f"unguarded (non-idempotent) base DDL: {unguarded}"


def test_base_schema_relative_order_of_dependent_objects():
    """Referencing statements must come after the tables they reference."""
    from services.runtime import migrations

    schema = migrations.POSTGRES_SCHEMA

    def first(fragment: str) -> int:
        for i, stmt in enumerate(schema):
            if fragment in stmt:
                return i
        raise AssertionError(f"base schema lost statement containing {fragment!r}")

    # ``runs`` and ``workers`` moved OUT of base_schema into the single DDL owner
    # ``agentos_core`` (which runs FIRST), so base_schema no longer declares them — it
    # only REFERENCES them. Pin that ownership here so an ALTER/CREATE cannot creep back.
    for owned in ("CREATE TABLE IF NOT EXISTS runs (",
                  "CREATE TABLE IF NOT EXISTS workers ("):
        assert not any(owned in stmt for stmt in schema), (
            f"base_schema re-declares {owned!r} — agentos_core owns it (B-P1-06)")
    assert any("REFERENCES runs(run_id)" in stmt for stmt in schema)
    assert first("CREATE TABLE IF NOT EXISTS sessions (") < first("idx_sessions_tenant")
    assert first("CREATE TABLE IF NOT EXISTS session_worker_binding (") < first(
        "ADD COLUMN IF NOT EXISTS service_eligible")
    assert first("CREATE TABLE IF NOT EXISTS portal_catalog (") < first("INSERT INTO portal_catalog")
    assert first("CREATE TABLE IF NOT EXISTS workflow_drafts (") < first("idx_workflow_drafts_owner")
    # the entities column must exist before the seed that writes it
    assert first("ADD COLUMN IF NOT EXISTS entities") < first("'cqt_portal'")


def test_base_schema_data_seeds_are_reinsert_safe():
    """Seed INSERTs stay re-runnable — never a duplicate-key on a second boot.

    Was ``..._use_conflict_safe_upserts``, which required ON CONFLICT literally. That
    stopped being expressible for the portal_catalog seeds once TD-0140 widened the
    primary key to (tenant_id, source_system): an ON CONFLICT may only name a real
    unique constraint, and naming ``source_system`` alone now fails at every boot with
    "no unique or exclusion constraint matching the ON CONFLICT specification". The
    guarantee this pins is the OUTCOME (re-insert is a no-op), so a ``WHERE NOT EXISTS``
    guard satisfies it exactly as well — and, unlike ON CONFLICT, is independent of the
    key's shape.
    """
    from services.runtime import migrations

    inserts = [s for s in migrations.POSTGRES_SCHEMA if "INSERT INTO" in s.upper()]
    assert inserts, "expected the portal_catalog seeds in the base list"
    for stmt in inserts:
        assert "ON CONFLICT" in stmt or "WHERE NOT EXISTS" in stmt, (
            f"seed with no re-insert guard: {stmt.strip()[:80]}"
        )


# ──────────────────────────── 3. import surface ───────────────────────────────

def test_public_import_surface_preserved():
    from services.runtime import migrations

    for name in _PUBLIC_SURFACE:
        assert hasattr(migrations, name), f"{name} disappeared from the migrations package"
    assert migrations._MIGRATION_ADVISORY_LOCK == 0x41474F50
    assert list(inspect.signature(migrations.apply).parameters) == ["conn", "lock_wait_seconds"]
    assert list(inspect.signature(migrations.record_version).parameters) == [
        "conn", "version", "applied_by"]


def test_from_import_style_used_by_callers_still_works():
    """The exact import forms used by store.py / migrate.py / the test suite."""
    from services.runtime.migrations import (  # noqa: F401
        _MIGRATION_ADVISORY_LOCK,
        POSTGRES_SCHEMA,
        apply,
        apply_postgres,
        record_version,
    )

    assert callable(apply) and callable(apply_postgres) and callable(record_version)


def test_step_modules_do_not_shadow_registry_ownership():
    """The step modules hold wrappers only — the runner/pipeline/ledger stay in the
    package module, which is what ``apply`` monkeypatching and the ordering guard
    (``inspect.getsource(migrations._apply_all)``) depend on."""
    from services.runtime import migrations
    from services.runtime.migrations import _steps_core, _steps_platform

    assert migrations.apply.__module__ == "services.runtime.migrations"
    assert migrations._apply_all.__module__ == "services.runtime.migrations"
    assert migrations.record_version.__module__ == "services.runtime.migrations"
    for mod in (_steps_core, _steps_platform):
        for owned in ("apply", "_apply_all", "record_version"):
            assert not hasattr(mod, owned), f"{mod.__name__} must not define {owned}"


def test_apply_resolves_apply_all_through_the_package_namespace(monkeypatch):
    """``apply`` must call the module-level ``_apply_all`` attribute (not a value
    captured at import time) — test_migration_advisory_lock.py substitutes it."""
    from services.runtime import migrations

    calls: list[str] = []

    class _FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            calls.append(sql.split()[0].upper())

        def fetchone(self):
            return {"acquired": True}

    class _FakeConn:
        def cursor(self):
            return _FakeCursor()

        def commit(self):
            calls.append("COMMIT")

    seen: list[object] = []
    monkeypatch.setattr(migrations, "_apply_all", lambda conn: seen.append(conn))
    # ``apply`` also runs the post-migrate schema canary. Its probes would read this
    # fake cursor's single scripted row and conclude the forbidden v2 column exists —
    # that canary has its own tests; this one is about the ``_apply_all`` indirection.
    monkeypatch.setattr(migrations, "assert_required_schema", lambda conn: None)
    conn = _FakeConn()
    migrations.apply(conn)
    assert seen == [conn], "apply() did not dispatch through migrations._apply_all"
    assert calls[0] == "SELECT", "apply() must acquire the advisory lock first"
    assert any(c == "SET" for c in calls), "apply() must still bound DDL lock waits"


# ──────────────────────────── 4. size budget ──────────────────────────────────

def test_registry_sources_within_loc_budget():
    """No source file in the migrations package may exceed 500 LOC."""
    oversized = {
        path.name: sum(1 for _ in path.open(encoding="utf-8"))
        for path in sorted(_MIGRATIONS_DIR.glob("*.py"))
        if sum(1 for _ in path.open(encoding="utf-8")) > 500
    }
    assert oversized == {}, f"migration sources over the 500-LOC budget: {oversized}"


# ──────────────────────────── 5. real PostgreSQL parity ───────────────────────

pg = pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — migration-registry PostgreSQL parity skipped",
)


def _split_dsn(dsn: str) -> tuple[str, str]:
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


@pytest.fixture
def throwaway_dsn():
    """Create a uniquely-named throwaway DB; yield its DSN; drop it in teardown."""
    psycopg = pytest.importorskip("psycopg")
    admin_dsn, base = _split_dsn(_PG_URL or "")
    dbname = f"agentos_test_regsplit_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        admin.close()
    try:
        yield f"{base}/{dbname}"
    finally:
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s",
                (dbname,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


def _schema_signature(conn) -> dict[str, list]:
    """Tables, columns (+types/nullability/defaults), constraints and indexes."""
    sig: dict[str, list] = {}
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_schema, table_name FROM information_schema.tables
            WHERE table_schema IN ('public','domain') ORDER BY 1,2
            """
        )
        sig["tables"] = [tuple(r) for r in cur.fetchall()]
        cur.execute(
            """
            SELECT table_schema, table_name, column_name, data_type, udt_name,
                   is_nullable, column_default, character_maximum_length
            FROM information_schema.columns
            WHERE table_schema IN ('public','domain')
            ORDER BY table_schema, table_name, column_name
            """
        )
        sig["columns"] = [tuple(r) for r in cur.fetchall()]
        cur.execute(
            """
            SELECT n.nspname, rel.relname, con.conname, con.contype,
                   pg_get_constraintdef(con.oid), con.convalidated
            FROM pg_constraint con
            JOIN pg_class rel ON rel.oid = con.conrelid
            JOIN pg_namespace n ON n.oid = rel.relnamespace
            WHERE n.nspname IN ('public','domain') ORDER BY 1,2,3
            """
        )
        sig["constraints"] = [tuple(r) for r in cur.fetchall()]
        cur.execute(
            """
            SELECT schemaname, tablename, indexname, indexdef FROM pg_indexes
            WHERE schemaname IN ('public','domain') ORDER BY 1,2,3
            """
        )
        sig["indexes"] = [tuple(r) for r in cur.fetchall()]
    return sig


def _full_migrate(conn) -> None:
    """The production fresh-DB order (mirrors services/runtime/migrate.py)."""
    from services.runtime import (
        migrations,
        migrations_phase3,
        migrations_phase4b,
        migrations_phase4c,
    )

    migrations.apply(conn)
    migrations_phase4b.apply_up(conn)
    migrations_phase3.apply_phase3(conn)
    migrations_phase4c.apply_up(conn)
    migrations.apply(conn)


@pg
def test_fresh_migrate_builds_schema_and_reapply_is_idempotent(throwaway_dsn):
    """Fresh DB → full migrate → schema signature; re-running the registry twice
    more leaves that signature byte-identical (idempotency), so an
    already-migrated database is untouched by a redeploy."""
    psycopg = pytest.importorskip("psycopg")
    from services.runtime import migrations

    with psycopg.connect(throwaway_dsn) as conn:
        _full_migrate(conn)
        after_fresh = _schema_signature(conn)

    assert len(after_fresh["tables"]) > 60, "fresh migrate did not build the schema"
    names = {t for _s, t in after_fresh["tables"]}
    for expected in ("runs", "run_steps", "approvals", "audit_events", "sessions",
                     "workers", "workflows", "tasks", "portal_catalog", "domains"):
        assert expected in names, f"fresh migrate missing {expected}"

    with psycopg.connect(throwaway_dsn) as conn:
        migrations.apply(conn)
        migrations.apply(conn)
        after_reapply = _schema_signature(conn)

    for key in ("tables", "columns", "constraints", "indexes"):
        assert after_reapply[key] == after_fresh[key], f"re-running the registry changed {key}"


@pg
def test_existing_database_is_not_modified_by_a_second_full_migrate(throwaway_dsn):
    """A database already at the target schema stays identical when the whole
    fresh-DB sequence runs again (the redeploy path), including seeded rows."""
    psycopg = pytest.importorskip("psycopg")

    with psycopg.connect(throwaway_dsn) as conn:
        _full_migrate(conn)
        before = _schema_signature(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT source_system, display_name, entities::text "
                        "FROM portal_catalog ORDER BY source_system")
            seeds_before = [tuple(r) for r in cur.fetchall()]

    with psycopg.connect(throwaway_dsn) as conn:
        _full_migrate(conn)
        after = _schema_signature(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT source_system, display_name, entities::text "
                        "FROM portal_catalog ORDER BY source_system")
            seeds_after = [tuple(r) for r in cur.fetchall()]

    for key in ("tables", "columns", "constraints", "indexes"):
        assert after[key] == before[key], f"second full migrate changed {key}"
    assert seeds_after == seeds_before, "seed rows were rewritten by the second migrate"


@pg
def test_registry_executes_steps_in_the_declared_order(throwaway_dsn):
    """Runtime proof (not just AST): during a real migrate every step fires exactly
    once, in the order ``_apply_all`` declares."""
    psycopg = pytest.importorskip("psycopg")
    from services.runtime import migrations

    observed: list[str] = []
    originals = {name: getattr(migrations, name) for name in _EXPECTED_APPLY_ORDER}

    def _recorder(name, fn):
        def _call(conn, *args, **kwargs):
            observed.append(name)
            return fn(conn, *args, **kwargs)
        return _call

    for name, fn in originals.items():
        setattr(migrations, name, _recorder(name, fn))
    try:
        with psycopg.connect(throwaway_dsn) as conn:
            _full_migrate(conn)
            first_pass = observed[:len(_EXPECTED_APPLY_ORDER)]
            observed.clear()
            migrations.apply(conn)
            second_pass = list(observed)
    finally:
        for name, fn in originals.items():
            setattr(migrations, name, fn)

    assert first_pass == _EXPECTED_APPLY_ORDER
    assert second_pass == _EXPECTED_APPLY_ORDER, "a re-run skipped or reordered steps"
