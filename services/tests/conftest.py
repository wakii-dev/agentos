"""Shared fixtures for services/tests.

Provides ``auto_approve_governance`` to short-circuit the
``Executor._handle_governance_gate`` step for tests that load
``finance.tax_reconciliation.v2.json`` but do NOT exercise the real
governance/approval flow.

Sets AGENTOS_DB_URL to the per-worker PostgreSQL test database (PG-only
harness — SQLite is no longer a test backend). ``_ensure_test_db_url`` binds
it at import and raises if ``AGENTOPS_TEST_PG_URL`` is not a postgresql:// DSN.
"""
from __future__ import annotations

import base64
import contextlib
import os
# Phase 1 auth: boot fail-loud thiếu secret; suite cần 1 key xác định (prod vẫn fail-closed)
os.environ.setdefault("AGENTOS_AUTH_SECRET", "agentos-test-suite-secret")
import tempfile
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import pytest_asyncio

from services.runtime.session_vault_bindings import SupersedeCode, SupersedeOutcome


# ── Provider-agnostic LLM (D1 conversation-qa-scoring): pin the harness to Anthropic ──
# The CODE default for the light/standard tiers is now the local ollama
# (openai_compat) provider, but the existing test suite mocks the Anthropic client
# (``svc._client``) and asserts Claude-tier model ids + pricing. Pin all tiers to
# ``anthropic`` here (setdefault → an explicit per-test monkeypatch still wins) so
# every existing test is byte-identical to before; the new openai_compat dispatch
# tests set ``LLM_PROVIDER_*=openai_compat`` explicitly.
os.environ.setdefault("LLM_PROVIDER_LIGHT", "anthropic")
os.environ.setdefault("LLM_PROVIDER_STANDARD", "anthropic")
os.environ.setdefault("LLM_PROVIDER_HEAVY", "anthropic")


# ``TestSessionVault`` lives in its own module (code-health §6.2 — conftest is at its legacy
# size ceiling); re-exported so ``from services.tests.conftest import …`` keeps working.
from ._directory_seam import _directory_unknown_for_auto_doors  # noqa: E402,F401 — R-10 seam
from ._session_vault_double import TestSessionVault  # noqa: E402
from ._object_store_fixture import object_store  # noqa: E402,F401 — in-memory MinIO seam (TD-0495)
from ._env_isolation import pytest_runtest_protocol  # noqa: E402,F401 — env reset per test (#1578)
# Monkey-patch SessionVault at import time so tests don't need PostgreSQL
import services.runtime.session_vault as _sv_mod
_sv_mod.SessionVault = TestSessionVault  # type: ignore[misc]


# ── Stage 3 conftest default DB — PG-only ────────────────────────────────────
# The DEFAULT test DB is a per-worker PostgreSQL database cloned from a migrate-once
# template, so the ENTIRE suite runs on real Postgres. (Historical: this was once an
# opt-in AGENTOS_TEST_PG_FLIP flag layered over a per-worker SQLite file; that flag is
# now retired and PG is unconditional — see the note below. Design notes:
# docs/_handoff/stage-2-done.md.)

from . import _pg_admin  # noqa: E402 — shared admin connection + clone lifecycle (TD-0511)

_PG_FLIP_URL = os.environ.get("AGENTOPS_TEST_PG_URL", "")
# PG-ONLY harness (Stage 3): PostgreSQL is the ONLY test backend — no SQLite, ever.
# AGENTOPS_TEST_PG_URL (a postgresql:// DSN — the kind cluster PG) is REQUIRED. The
# legacy AGENTOS_TEST_PG_FLIP opt-in flag is retired (PG is now unconditional).
_PG_FLIP_ON = _PG_FLIP_URL.startswith(("postgresql://", "postgres://"))
_flip_ready_workers: set[str] = set()
# Template + per-worker DBs persist across runs and are NAMED by the migration code of THIS
# tree (TD-1407): another worktree's migrations can never leak into, or re-migrate, ours.
_MIGRATION_FINGERPRINT = _pg_admin.migration_fingerprint(Path(__file__).resolve().parents[2])
_PG_FLIP_TEMPLATE = _pg_admin.template_name(_MIGRATION_FINGERPRINT)


def _flip_swap(dsn: str, db: str) -> str:
    return _pg_admin.swap_db(dsn, db)


def _flip_worker_db(worker: str) -> str:
    return _pg_admin.worker_db_name(_MIGRATION_FINGERPRINT, worker)


def _flip_admin_dsn() -> str:
    return _pg_admin.swap_db(_PG_FLIP_URL, "postgres")


def _flip_migrate(dsn: str) -> None:
    """The production fresh-DB migrate sequence (mirrors ``migrate.main``)."""
    import psycopg

    from services.runtime import (
        migrations, migrations_phase3, migrations_phase4b, migrations_phase4c,
    )
    with psycopg.connect(dsn) as conn:
        migrations.apply(conn)
        migrations_phase4b.apply_up(conn)
        migrations_phase3.apply_phase3(conn)
        migrations_phase4c.apply_up(conn)
        migrations.apply(conn)


def _flip_ensure_template() -> None:
    """Create + migrate the session template DB ONCE per process.

    TD-0511: this used to open a FRESH admin connection and take a cluster-wide
    advisory lock on EVERY test — one of the four per-test handshakes that
    saturated the Docker published-port proxy. ``_pg_admin.ensure_template``
    memoises per process, reuses the shared admin connection, and holds the
    advisory lock across the migration so a concurrent worker can no longer clone
    a half-migrated template."""
    _pg_admin.ensure_template(_flip_admin_dsn(), _PG_FLIP_TEMPLATE, _flip_migrate,
                              fingerprint=_MIGRATION_FINGERPRINT)


def _flip_worker_url(worker: str) -> str:
    """Ensure the per-worker PG DB exists (cloned from the migrated template). Cached."""
    db = _flip_worker_db(worker)
    if worker not in _flip_ready_workers:
        _flip_ensure_template()
        _pg_admin.ensure_worker_db(_flip_admin_dsn(), db, _PG_FLIP_TEMPLATE,
                                   _MIGRATION_FINGERPRINT)
        _flip_ready_workers.add(worker)
    return _flip_swap(_PG_FLIP_URL, db)


def _ensure_test_db_url() -> None:
    """Bind AGENTOS_DB_URL to the per-worker PostgreSQL test database (PG-only).

    Each xdist worker gets its OWN PG database cloned from a migrate-once template;
    per-test isolation is the autouse clone fixture below. There is no SQLite path —
    a missing / non-postgresql DSN raises (the harness fails closed).
    """
    if _PG_FLIP_ON:
        # PG-ONLY: the DEFAULT test DB is a per-worker PostgreSQL database, cloned from
        # a migrate-once template. xdist gives each worker its OWN DB (authoritative
        # per-worker rebind is finalised in pytest_configure); per-test isolation is the
        # autouse clone fixture below. NO SQLite is ever created.
        worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
        os.environ["AGENTOS_DB_URL"] = _flip_worker_url(worker)
    else:
        raise RuntimeError(
            "PG-only test harness: AGENTOPS_TEST_PG_URL must be a postgresql:// DSN "
            "(e.g. the kind cluster PG via port-forward). SQLite is no longer supported "
            "— see docs/_handoff/test-harness-pg-only-execution.md."
        )
    # ── Connection POOLING is ON in the harness (TD-0511) ────────────────────
    # It used to be forced OFF here, which made every single DB operation open a
    # BRAND-NEW TCP connection to the test Postgres. Measured consequence on
    # macOS/Docker Desktop: ~175 new connections/second during `pytest services -n 4`,
    # which is past what the published-port path + the (single-threaded) postmaster
    # accept loop can complete — connections are closed during the libpq startup
    # handshake and libpq reports
    #     connection failed: … server closed the connection unexpectedly
    # 1964 times in one baseline run, with NO server-side error and only ~11/100
    # backends in use. Proof it is a RATE and not a COUNT limit: after cutting the
    # per-test connection count the suite got 2.6× faster (28:04 → 10:40) and the
    # failures went UP (538 → 3216), because the same work was packed into less time.
    #
    # Pooling is what production already does (``db_pool_enabled`` defaults True), so
    # this makes the harness MORE production-like, not less. A pool reuses a handful
    # of connections per worker process instead of opening thousands, which removes
    # the rate entirely.
    #
    # Sizing: a small pool with a SHORT acquire timeout. ``pooled_connection`` is
    # fail-safe by design — on PoolTimeout it degrades to a direct connect rather
    # than hanging — so a saturated pool can never reproduce the old
    # "-n0 builds many workflows → PoolTimeout hang" failure mode that originally
    # motivated disabling it; it just falls back for that one call.
    # ``setdefault`` so an explicit external override still wins, and the
    # pool-specific tests (test_db_pool.py) keep monkeypatching their own values.
    os.environ.setdefault("AGENTOS_DB_POOL_ENABLED", "true")
    os.environ.setdefault("AGENTOS_DB_POOL_MAX_SIZE", "8")
    os.environ.setdefault("AGENTOS_DB_POOL_TIMEOUT_S", "5")
    # Disable M1 synthetic-only gate for tests (unless explicitly testing it)
    os.environ.setdefault("AGENTOS_AI_SYNTHETIC_ONLY", "false")
    # Wave B1: CI has no sentence-transformers, so the knowledge-layer embedding
    # provider defaults to the deterministic mock here. Production leaves this
    # unset → 'local' (real multilingual model). A test that needs a specific
    # dim/backend can monkeypatch these env vars.
    os.environ.setdefault("AGENTOS_EMBEDDING_BACKEND", "mock")
    os.environ.setdefault("AGENTOS_EMBEDDING_DIM", "768")


_ensure_test_db_url()


def _rebind_store_to_worker_db(config) -> None:
    """Point THIS xdist worker at its OWN SQLite file and rebuild the already-built
    API app store to match.

    Why this is needed: ``conftest`` runs ``_ensure_test_db_url`` at import on the
    CONTROLLER, which sets ``AGENTOS_DB_URL`` to the ``-master`` file. xdist forks
    workers that INHERIT that env var, so every worker's ``_ensure_test_db_url``
    sees it already set and skips the per-worker branch → all workers (and the
    controller) share one file → cross-process row stomping (the real isolation
    defect). ``pytest_configure`` runs IN each worker with the authoritative worker
    id on ``config.workerinput``; here we override the inherited URL with the
    worker-specific file and rebind ``services.api.app._store`` (already created at
    import) to a fresh Store on that file. ``-n0`` has no ``workerinput`` → no-op,
    leaving the ``-master`` file as before."""
    workerinput = getattr(config, "workerinput", None)
    if not workerinput:
        return  # controller / -n0 — nothing to rebind
    if _PG_FLIP_ON:
        # FLAG-GATED flip: bind THIS worker to its OWN per-worker PG DB and rebind the
        # app store singleton (built on the inherited master DB at import time).
        worker = workerinput.get("workerid") or os.environ.get("PYTEST_XDIST_WORKER", "master")
        pg_url = _flip_worker_url(worker)
        os.environ["AGENTOS_DB_URL"] = pg_url
        try:
            import services.api.app as _app_mod
            from services.runtime.store import Store

            _app_mod._store = Store(pg_url)
        except Exception:  # noqa: BLE001 — best-effort rebind; never break startup
            pass
        return
    # PG-only: _PG_FLIP_ON is always true here (a non-postgresql DSN raises in
    # _ensure_test_db_url before we get this far), so there is no SQLite fallback.


def pytest_configure(config):
    """pytest_configure runs after collection; ensure env still set + (under xdist)
    rebind this worker to its own DB file."""
    _ensure_test_db_url()
    _rebind_store_to_worker_db(config)


def pytest_collection_modifyitems(config, items):
    """Re-assert AGENTOS_DB_URL AFTER all test modules have been imported."""
    _ensure_test_db_url()


def pytest_sessionfinish(session, exitstatus):
    """Sweep orphaned harness databases and close the shared admin connection.

    TD-0511. Per-test clones are dropped by their own fixture, but a worker killed
    hard (``SIGKILL`` / ``--timeout``) never runs teardown, so clones leaked and
    accumulated (the baseline run left 82 ``agentos_flip_*`` + 12 ``agentos_t_*``
    behind). This sweep runs in EVERY process (controller and each xdist worker)
    and only targets THIS worker's own throwaway names plus the generic
    ``agentos_t_*`` pool. Names carry this session's run id (``_pg_worker_tag``), so a
    concurrently-running suite is never disturbed.
    The per-worker default DB (``agentos_flip_<fp8>_<worker>``) and this tree's template
    are explicitly kept; other fingerprints' ones only go once unused for 72h.
    """
    if not _PG_FLIP_ON:
        return
    admin = _flip_admin_dsn()
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    try:
        _pg_admin.sweep(
            admin,
            [
                f"agentos_flip_{_pg_worker_tag()}\\_%",  # per-test default clones (this run only)
                f"agentos_t_{_pg_worker_tag()}\\_%",    # pg_store fidelity clones
                f"agentos_tmpl_{os.getpid()}",          # this process's pg_store template
            ],
            keep={_PG_FLIP_TEMPLATE, _flip_worker_db(worker)},
        )
        _pg_admin.sweep_stale(admin)  # TD-0558: ANY run's clones older than 6h (epoch-gated)
        # TD-1407: other fingerprints' template/worker DBs unused for 72h (exact names only)
        _pg_admin.sweep_stale_harness_dbs(admin, own_fingerprint=_MIGRATION_FINGERPRINT)
        if _pg_admin.DROP_FAILURES:
            # Visible, not swallowed: a teardown regression must be noticed.
            print(
                f"\n[TD-0511] {len(_pg_admin.DROP_FAILURES)} throwaway DB(s) could not "
                f"be dropped: {_pg_admin.DROP_FAILURES[:5]}"
            )
    finally:
        _pg_admin.close()


@pytest.fixture(autouse=True)
def _restore_db_url_env():
    """Re-assert AGENTOS_DB_URL before every test."""
    _ensure_test_db_url()
    yield


@pytest.fixture(autouse=True)
def _clear_sot_cache():
    """Drop the unified sot_cache L1 (in-proc) state before every test so the
    module-level cache (keyed by namespace:key) can't leak a value resolved by one
    test into another — each test starts with a cold cache, reading the store it
    seeded. (L2 Redis is not configured in unit tests, so there is nothing shared
    there; sot_cache-specific tests stand up their own fake Redis explicitly.)"""
    from services.runtime import sot_cache

    sot_cache.clear_all()
    yield
    sot_cache.clear_all()


# ── SoT store-singleton + registry reset ─────────────────────────────────────
#
# The config→SoT migration introduced module-level in-memory store SINGLETONS
# (a ``_store`` global resolved lazily via ``select_backend`` — falls back to an
# in-memory backend when no Postgres is configured, as in unit tests). Each such
# singleton holds rows for the whole worker process, so within one xdist worker
# (``--dist loadgroup`` packs related tests onto the same worker) a row seeded by
# one test would otherwise leak into the next — making outcomes order-dependent.
#
# ``reset_store()`` drops the ``_store`` singleton (re-resolved fresh on next use,
# i.e. a clean in-memory backend) AND busts the derived sot_cache namespaces. We
# enumerate every module exposing ``reset_store`` (grep "def reset_store") so a
# newly-added store is covered the moment its module path is listed here.
#
# Robustness: a store that is mid-refactor / absent must NEVER break the fixture
# — every import and call is guarded so a missing module or a raising reset is
# skipped rather than failing the test it wraps. Resets are cheap in-memory ops
# (drop a dict / set a global to None), so this does not slow the suite.
_SOT_STORE_MODULES = (
    "services.api.marketplace_store",
    "services.api.teams_chat_store",
    "services.api.teams_session_store",
    "services.runtime.skill_types.skill_type_store",
    "services.runtime.skill_types.proposals",
    "services.runtime.departments_store",
    "services.runtime.domain_pack_review_store",
    "services.runtime.domain_redaction_store",
    "services.runtime.domain_registry_store",
    "services.runtime.nist_store",
    "services.runtime.rbac_permissions_store",
    "services.runtime.tenant_domains_store",
    "services.runtime.tenant_registry",
    "services.runtime.tools.tool_catalog_store",
)


def _reset_sot_stores() -> None:
    """Reset every SoT store singleton. Best-effort + isolated per module so one
    bad/absent module cannot abort the reset of the others."""
    import importlib

    for mod_path in _SOT_STORE_MODULES:
        try:
            mod = importlib.import_module(mod_path)
        except Exception:  # noqa: BLE001 — a module absent / mid-refactor must not break isolation
            continue
        reset = getattr(mod, "reset_store", None)
        if not callable(reset):
            continue
        try:
            reset()
        except Exception:  # noqa: BLE001 — a single store's reset failing must not abort the rest
            continue


def _reset_worker_registry() -> None:
    """Reset the in-process worker registry to its clean CANONICAL state.

    ``WorkerRegistry`` has no ``reset()`` of its own — it is seeded at import from
    ``_BOOTSTRAP`` and then mutated in place (route admin handlers call
    ``load_from_db()`` which REPLACES ``_workers`` with whatever the test DB holds,
    and several tests ``register()`` extra workers). Left unreset, a test that wrote
    workers leaves the registry holding foreign workers for the next test.

    The clean state is the FULL canonical roster (``register_all_rosters`` — the 27
    bootstrap + finance + enterprise + pure-LLM personas the app boot itself loads),
    NOT the
    7-worker ``_BOOTSTRAP`` subset: route/run tests (and import-time registrations
    like ``test_run_start_binding``'s ``register_finance_workers``) depend on the
    finance fetch personas (``automation_cqt_browser`` …) being present. We rebuild
    from the canonical roster so the registry is both LEAK-FREE and COMPLETE, and
    detach the store so the next test re-attaches its own. ``register_all_rosters``
    is idempotent (upsert by worker_id) and in-memory only — cheap, no DB writes."""
    try:
        from services.runtime.workers import registry as _reg
        from services.runtime.workers.worker_seed import register_all_rosters
    except Exception:  # noqa: BLE001 — registry absent must not break isolation
        return
    worker_registry = getattr(_reg, "worker_registry", None)
    if worker_registry is None:
        return
    try:
        worker_registry._workers = {}
        worker_registry._store = None
        register_all_rosters(worker_registry)
    except Exception:  # noqa: BLE001 — best-effort; fall back to bootstrap subset
        try:
            worker_registry._workers = {}
            worker_registry._store = None
            for spec in getattr(_reg, "_BOOTSTRAP", None) or ():
                worker_registry.register(spec)
        except Exception:  # noqa: BLE001
            pass


def _reset_tool_registry() -> None:
    """Reset the ToolRegistry singleton (class-level ``_instance``) so a tool
    registered by one test does not linger for the next."""
    try:
        from services.runtime.tools.registry import ToolRegistry
    except Exception:  # noqa: BLE001 — tool registry absent must not break isolation
        return
    reset = getattr(ToolRegistry, "reset", None)
    if callable(reset):
        try:
            reset()
        except Exception:  # noqa: BLE001
            pass


@pytest.fixture(autouse=True)
def _reset_sot_singletons():
    """Reset ALL SoT store singletons + the worker/tool registries around every
    test so no in-memory rows / cached registry data leak across tests sharing a
    worker process (the actual fix for the ``--dist loadgroup`` order-dependence).

    Ordered AFTER ``_clear_sot_cache`` (which only drops the sot_cache L1): both
    are needed — the cache and the backing store each hold state. ``reset_store``
    also re-busts its own cache namespaces, so doing the store reset here (cache
    already cleared by the outer fixture) leaves everything cold."""
    _reset_sot_stores()
    _reset_worker_registry()
    _reset_tool_registry()
    yield
    _reset_sot_stores()
    _reset_worker_registry()
    _reset_tool_registry()


@pytest.fixture(autouse=True)
def _restore_operations_registry():
    """Snapshot + restore the GLOBAL operations registry
    (``services.runtime.operations.base.REGISTRY``) around every test.

    The interpreter resolves op ``kind`` against this single process-wide dict
    (``@register(kind)`` mutates it in place). A test that registers a custom op
    at module/test scope — e.g. ``test_interpreter_iteration.py``'s
    ``@register('entity_gate')`` — leaks that key into every subsequent test on
    the same xdist worker. Worse: if a leaked op SHADOWS or interferes with a
    canonical op's resolution, a gold-standard parity test (which asserts the
    interpreter ran ``merge``/``transform`` over real DataFrames) can flake
    green-while-broken or red-spuriously. Snapshotting the dict's keys here and
    deleting any keys a test added (restoring overwritten ones) makes the
    registry leak-free regardless of how a test mutates it — without each test
    needing its own teardown. This is in-memory only (a shallow dict copy), so it
    adds no measurable cost to the suite."""
    try:
        from services.runtime.operations import base as _ops_base
    except Exception:  # noqa: BLE001 — operations module absent must not break isolation
        yield
        return
    snapshot = dict(_ops_base.REGISTRY)
    try:
        yield
    finally:
        # Drop keys a test added; restore originals a test may have overwritten.
        for k in list(_ops_base.REGISTRY.keys()):
            if k not in snapshot:
                del _ops_base.REGISTRY[k]
        _ops_base.REGISTRY.update(snapshot)


@pytest.fixture(autouse=True)
def _guard_default_allow(monkeypatch):
    """Default the platform content guard to ALLOW across the whole suite.

    The guard tier (``gemma4:e4b``) is a REAL model endpoint the test harness does
    not run. Now that KB chat (``kb_answer``) and the team-building assistant
    (``chat_worker``) call ``guard.check_input`` / ``check_output`` on every real
    (non-mock) turn, an un-doubled guard would hit a missing endpoint and fail
    CLOSED — blocking every conversational test. This autouse fixture doubles the
    guard's LLM seam with a canned ``allow`` verdict and turns the Redis
    verdict-cache off, so a turn behaves exactly as it did before the guard
    existed, UNLESS a test overrides the seam.

    Guard-specific tests (``test_guard_engine``, ``test_kb_guard_wiring``,
    ``test_guard_surfaces``) re-patch ``engine._llm_service`` in their own body —
    applied AFTER this fixture on the SHARED ``monkeypatch``, so their patch wins
    and is reverted first, restoring this default. The bake-off runner tests
    double at their own ``make_endpoint_judge`` seam, untouched by this. Best-effort:
    a guard-package import failure makes this a no-op."""
    try:
        from types import SimpleNamespace

        from services.runtime.ai.guard import engine as _guard_engine
    except Exception:  # noqa: BLE001 — guard package absent must never break isolation
        yield
        return

    class _AllowGuardLLM:
        def complete(self, **_kwargs):
            return SimpleNamespace(
                text='{"label":"allow","category":"none"}',
                model="test-guard", provider="openai_compat")

    monkeypatch.setattr(_guard_engine, "_llm_service", lambda: _AllowGuardLLM(), raising=False)
    monkeypatch.setattr(_guard_engine, "_redis", lambda: None, raising=False)
    yield


# ── Code-canonical skill_type baseline (captured ONCE, BEFORE any app-boot overlay) ──
#
# ``services.runtime.skill_types._SKILL_TYPES`` is populated at *module import* by the
# ``register_skill_type(...)`` calls (the CODE source of truth: e.g. fetch →
# ``default_tools=["http_fetch"]``, delegation_level=L0). At APP boot,
# ``skill_type_store.seed_and_load_registry()`` OVERLAYS DB-backed metadata
# (``default_tools`` / ``delegation_level`` / labels) onto that same dict so an admin
# edit is live without a redeploy — and the admin-edit ROUTE re-runs that overlay too.
#
# THE BUG this guards (pollution_hunter): under xdist a test (``test_sot_closeout_a1``'s
# ``PUT /admin/skill-types/fetch`` → ``default_tools=["http_fetch","db_query"]``) can leak
# its edit into the PER-WORKER DB. The app-boot overlay then re-poisons the process-global
# ``_SKILL_TYPES["fetch"]["default_tools"]`` with ``db_query`` for the WHOLE worker. The
# previous per-test SNAPSHOT (taken at setup) captured that ALREADY-POLLUTED state — app is
# imported at COLLECTION, before the first test runs — so it "restored" to the polluted
# value forever. ``validate_skill_spec`` → ``resolve_allowed_tools("fetch")`` then saw
# ``db_query`` (an L1 tool on an L0 skill_type) and rejected EVERY fetch/upload worker
# ("[tool_delegation] … tool 'db_query' requires L1 but skill_type 'fetch' is only L0"),
# cascading into the golden / intake / spec_generator / api_fetch failures.
#
# FIX: snapshot the CODE-CANONICAL baseline HERE (conftest import runs BEFORE any test
# module imports ``services.api.app``, so the overlay has NOT yet mutated the dict) and
# RESET to it around every test — at SETUP too, so a test BODY is immune to a per-worker
# DB / overlay that already polluted the live dict. Deep-copied so the ``default_tools``
# LIST itself is restored (a shallow ``dict(v)`` shared the list — an in-place mutation
# survived the old reset). Production is untouched (test-only conftest).
try:  # noqa: SIM105 — best-effort capture; absence must never break collection
    import copy as _copy_skill_types
    import services.runtime.skill_types as _skill_types_mod

    _SKILL_TYPES_CODE_BASELINE: "dict | None" = {
        k: _copy_skill_types.deepcopy(v) for k, v in _skill_types_mod._SKILL_TYPES.items()
    }
except Exception:  # noqa: BLE001 — module absent / import-order edge: fall back to per-test snapshot
    _SKILL_TYPES_CODE_BASELINE = None


@pytest.fixture(autouse=True)
def _restore_skill_types_registry():
    """Reset the in-code skill_type dict (``services.runtime.skill_types._SKILL_TYPES``)
    to the CODE-CANONICAL baseline around every test (setup AND teardown).

    ``list_skill_types()`` / ``get_default_tools()`` / ``get_delegation_level()`` read this
    module-level dict directly. ``register_skill_type`` (proposal-approval / locale-backfill)
    and — critically — the DB-metadata OVERLAY (``skill_type_store.seed_and_load_registry``,
    run at app boot and after an admin edit) mutate it IN PLACE. Resetting to the baseline
    captured at conftest import (BEFORE the overlay can run) makes the catalog leak-free AND
    immune to a polluted per-worker DB that the overlay would otherwise re-apply: the dict
    is restored at SETUP so the test BODY starts clean, and at TEARDOWN so nothing leaks out.
    Deep copy so the ``default_tools`` list is restored too. Falls back to the legacy per-test
    snapshot if the baseline could not be captured."""
    try:
        from services.runtime import skill_types as _at
    except Exception:  # noqa: BLE001 — module absent must not break isolation
        yield
        return
    import copy as _copy

    if _SKILL_TYPES_CODE_BASELINE is not None:
        def _reset_to_baseline() -> None:
            _at._SKILL_TYPES.clear()
            _at._SKILL_TYPES.update(
                {k: _copy.deepcopy(v) for k, v in _SKILL_TYPES_CODE_BASELINE.items()}
            )

        _reset_to_baseline()  # SETUP: immune to a per-worker DB / overlay already polluting it
        try:
            yield
        finally:
            _reset_to_baseline()
        return

    # Fallback (baseline unavailable): legacy deep per-test snapshot/restore.
    snapshot = {k: _copy.deepcopy(v) for k, v in _at._SKILL_TYPES.items()}
    try:
        yield
    finally:
        _at._SKILL_TYPES.clear()
        _at._SKILL_TYPES.update(snapshot)


@pytest.fixture
def auto_approve_governance(monkeypatch):
    """Make ``Executor._handle_governance_gate`` return succeeded immediately."""
    from services.runtime import executor as _ex

    async def _passthrough(self, step, ctx):
        return {"status": "succeeded", "effect": "allow"}

    monkeypatch.setattr(_ex.Executor, "_handle_governance_gate", _passthrough)
    yield


@pytest_asyncio.fixture
async def temporal_env():
    """A real ``WorkflowEnvironment`` for end-to-end Temporal workflow tests
    (MR-L / P3-1).

    Tiered acquisition so the cancel proof is RUNNABLE (not silently skipped by
    the offline time-skipping server):

      1. ``AGENTOS_TEMPORAL_HOST`` set → connect to that live Temporal service via
         ``WorkflowEnvironment.from_client`` on the configured namespace. This is
         the CI path (``temporal-cancel-e2e`` stands up a Temporal service) — a
         cancelled run that ends ``failed`` instead of ``cancelled`` turns the
         pipeline RED.
      2. Else try ``WorkflowEnvironment.start_local`` (downloads + runs a local
         dev server) — the local developer fast lane.
      3. Else ``pytest.skip`` — no Temporal available (offline), so the proof is
         skipped HONESTLY rather than pretending to pass.

    Yields the ``WorkflowEnvironment``; the caller builds its own ``Worker``."""
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover — SDK guaranteed present in CI
        pytest.skip(f"temporalio testing unavailable: {exc}")

    host = os.environ.get("AGENTOS_TEMPORAL_HOST")
    env = None
    if host:
        from temporalio.client import Client

        from services.api.config import get_temporal_namespace
        try:
            client = await Client.connect(host, namespace=get_temporal_namespace())
            env = await WorkflowEnvironment.from_client(client)
        except Exception as exc:
            pytest.skip(f"AGENTOS_TEMPORAL_HOST set but connect failed: {exc}")
    else:
        try:
            env = await WorkflowEnvironment.start_local()
        except Exception as exc:
            pytest.skip(f"no live Temporal and start_local unavailable: {exc}")
    try:
        yield env
    finally:
        await env.shutdown()


# ─────────────────────────────────────────────────────────────────────────────
# PG-only harness keystone — Stage 1 of docs/_handoff/test-harness-pg-only-execution.md
#
# ``pg_store`` yields a REAL ``PgStore`` on an isolated PostgreSQL database cloned
# from a session template that was migrated ONCE via the production migrate sequence.
# This is the fidelity lane: tests that opt into ``pg_store`` exercise the exact PG
# behaviour (``%s`` placeholders, JSONB ``->>``/``::jsonb``, CHECK constraints,
# generated columns, ``ON CONFLICT``, advisory locks, multi-col ``RETURNING``,
# ``gen_random_uuid``) — the exact PG surface the harness runs on (PG-only; there is
# no SQLite backend left to diverge from).
#
# ``AGENTOPS_TEST_PG_URL`` (a ``postgresql://`` DSN, e.g. the kind cluster PG via
# port-forward) is REQUIRED by the harness; these fixtures clone isolated PG databases
# on top of it.
#
# AUTONOMOUS DECISION (logged in docs/design/test-harness-pg-only.html §Autonomous
# Decisions): the fixture uses a hand-rolled "session template DB + per-test
# ``CREATE DATABASE … TEMPLATE`` clone" (psycopg only) rather than wiring
# pytest-postgresql's ``postgresql_noproc`` into this heavyweight conftest (import-
# time SessionVault monkeypatch + autouse SoT resets + xdist worker rebind). Same
# template-clone speed, full lifecycle control, no fixture-ordering conflicts.
# ``pytest-postgresql`` stays in requirements as the documented CI/template path.
# ─────────────────────────────────────────────────────────────────────────────
import uuid as _uuid_pg

_AGENTOPS_TEST_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL", "")


def _pg_close_pool_for(dsn: str) -> None:
    """Close and forget the connection pool for a clone DSN before its DB is dropped.

    TD-0511. ``db_pool`` caches one pool per DSN in a process-global dict that never
    expires. Because the harness hands every test a FRESH clone DSN, leaving those
    cached would (a) leak a live connection per test and (b) leave pools pointing at
    DROPPED databases — which is exactly what produces
    ``FATAL: database "agentos_flip_…" does not exist``. Only THIS DSN's pool is
    closed, so the long-lived per-worker pool stays warm (that is the whole point of
    enabling pooling here)."""
    try:
        from services.runtime import db_pool

        with db_pool._pools_lock:
            pool = db_pool._pools.pop(dsn, None)
        if pool is not None:
            pool.close()
    except Exception:  # noqa: BLE001 — pool teardown must never fail a test
        pass


def _pg_mark_clone_migrated(dsn: str) -> None:
    """Tell the once-per-DSN schema guard that a FRESH clone is already migrated.

    TD-0511. A clone is created with ``CREATE DATABASE … TEMPLATE <template>`` and
    the template was migrated by this harness with the full production sequence, so
    the clone's schema is complete by construction. Without this, every test paid a
    redundant full DDL sweep: the guard is keyed by DSN and each test gets a fresh
    clone DSN, and ``services/conftest.py`` clears the guard's cache per test on top
    of that. ``Store()`` is built in ~11 places per request path, so that was ~38
    connections per test — enough to stop the macOS Docker published-port proxy from
    completing handshakes (~1.9k ``server closed the connection unexpectedly``).

    Only applied to databases this harness JUST cloned from a migrated template —
    never to a reused DB a test may have altered out of band, which is why the
    ancestor ``_reset_migration_apply_cache`` reset stays exactly as it is.
    """
    try:
        from services.runtime.migrations import mark_applied

        mark_applied(dsn)
    except Exception:  # noqa: BLE001 — a missing seam must never break the harness
        pass


def _pg_worker_tag() -> str:
    """Worker id + run id + start epoch for clone names (``_pg_admin.worker_tag``, TD-0558)."""
    return _pg_admin.worker_tag()


def _pg_swap_db(dsn: str, db: str) -> str:
    """Point ``dsn`` at database ``db`` on the same server (preserve creds/params)."""
    return _pg_admin.swap_db(dsn, db)


def _pg_migrate(dsn: str) -> None:
    """Run the full, fresh-DB-capable migrate sequence (mirrors migrate.main)."""
    import psycopg

    from services.runtime import (
        migrations,
        migrations_phase3,
        migrations_phase4b,
        migrations_phase4c,
    )

    with psycopg.connect(dsn) as conn:
        migrations.apply(conn)
        migrations_phase4b.apply_up(conn)
        migrations_phase3.apply_phase3(conn)
        migrations_phase4c.apply_up(conn)
        migrations.apply(conn)  # 2nd idempotent pass — tenant augmentation lands


def _pg_terminate_and_drop(admin_dsn: str, dbname: str) -> None:
    """Drop a throwaway test DB, evicting stragglers (TD-0511).

    Was: two fresh admin connections per call (``pg_terminate_backend`` then
    ``DROP DATABASE``), with every failure swallowed — so a background thread
    still holding the clone made the DROP fail and leak the database. Now: one
    statement (``DROP DATABASE … WITH (FORCE)``) on the shared per-process admin
    connection, with failures recorded for the session-end report."""
    _pg_admin.drop_clone(admin_dsn, dbname)


@pytest.fixture(scope="session")
def _pg_template():
    """Session template DB, migrated ONCE; per-test DBs clone it.

    Yields ``(admin_dsn, template_name)``. Defensively skips if ``AGENTOPS_TEST_PG_URL``
    is unset — though the PG-only harness already raises at import without it."""
    if not _AGENTOPS_TEST_PG_URL.startswith(("postgresql://", "postgres://")):
        pytest.skip("AGENTOPS_TEST_PG_URL (postgresql:// DSN) not set — PG fidelity lane only")
    admin = _pg_swap_db(_AGENTOPS_TEST_PG_URL, "postgres")
    template = f"agentos_tmpl_{os.getpid()}"
    _pg_admin.drop_clone(admin, template)
    _pg_admin.execute(admin, f'CREATE DATABASE "{template}"')
    _pg_migrate(_pg_swap_db(_AGENTOPS_TEST_PG_URL, template))
    try:
        yield admin, template
    finally:
        _pg_terminate_and_drop(admin, template)


def _pg_snapshot_app_bindings() -> tuple[Any, Any, str | None]:
    """``(app._store, app._executor, AGENTOS_DB_URL)`` as they are before a ``pg_store``
    test runs — the values :func:`_pg_restore_app_bindings` puts back."""
    import sys

    app_mod = sys.modules.get("services.api.app")
    return (getattr(app_mod, "_store", None), getattr(app_mod, "_executor", None),
            os.environ.get("AGENTOS_DB_URL"))


def _pg_unbind_kb_settings_from(dsn: str) -> None:
    """#1578: ``all_activities`` binds ``kb_settings_store`` and nothing unbound it — after the
    DB was dropped later ``effective()`` reads fell back to the seed. Unbind it with the DB."""
    import sys
    kbs = sys.modules.get("services.runtime.kb_settings_store")
    if getattr(getattr(kbs, "_bound_store", None), "dsn", None) == dsn:
        kbs.bind_store(None)


def _pg_restore_app_bindings(snapshot: tuple[Any, Any, str | None], dsn: str) -> None:
    """TD-0551. ``pg_store`` tests rebind the API app (``app_mod._store = pg_store``,
    often after ``importlib.reload(app_mod)``) and the per-test isolation fixture is
    skipped for them, so nothing restored it: after the clone was DROPPED the singleton
    still pointed at it and a LATER test failed on a database that no longer exists.
    Restore every binding that still points at ``dsn``; leave anything else alone."""
    import sys

    prev_store, prev_executor, prev_url = snapshot
    _pg_unbind_kb_settings_from(dsn)
    if os.environ.get("AGENTOS_DB_URL") == dsn:
        if prev_url is None:
            os.environ.pop("AGENTOS_DB_URL", None)
        else:
            os.environ["AGENTOS_DB_URL"] = prev_url
    app_mod = sys.modules.get("services.api.app")
    if app_mod is None:
        return
    if getattr(getattr(app_mod, "_store", None), "dsn", None) == dsn:
        app_mod._store = prev_store
    executor_store = getattr(getattr(app_mod, "_executor", None), "store", None)
    if getattr(executor_store, "dsn", None) == dsn:
        app_mod._executor = prev_executor


@contextlib.contextmanager
def _pg_store_clone(admin: str, template: str):
    """``pg_store``'s whole lifecycle (clone → yield → TD-0551 unbind → DROP); #1577."""
    from services.runtime.store import Store
    # Worker-scoped name: ``pytest_sessionfinish`` sweeps only THIS worker's orphans.
    name = f"agentos_t_{_pg_worker_tag()}_{_uuid_pg.uuid4().hex[:10]}"
    _pg_admin.create_clone(admin, name, template)
    _pg_mark_clone_migrated(_pg_swap_db(_AGENTOPS_TEST_PG_URL, name))
    store = Store(_pg_swap_db(_AGENTOPS_TEST_PG_URL, name))
    app_snapshot = _pg_snapshot_app_bindings()
    try:
        yield store
    finally:  # TD-0551: unbind the API singletons / env from THIS clone BEFORE the DROP
        _pg_restore_app_bindings(app_snapshot, store.dsn)
        if callable(close := getattr(store, "close", None)):
            with contextlib.suppress(Exception):  # best-effort; never fail teardown
                close()
        _pg_close_pool_for(store.dsn)
        _pg_terminate_and_drop(admin, name)


@pytest.fixture
def pg_store(_pg_template):
    """A real ``PgStore`` on an isolated clone of the migrated template, dropped after the
    test — for SQL needing a fresh DB (JSONB, advisory locks, …), not the per-worker one."""
    with _pg_store_clone(*_pg_template) as store:
        yield store


@pytest.fixture
def pg_store_lifecycle(_pg_template):
    """``with pg_store_lifecycle() as s:`` = one full ``pg_store`` setup + teardown."""
    return lambda: _pg_store_clone(*_pg_template)


@pytest.fixture
def pg_conn(pg_store):
    """A long-lived REAL psycopg connection (``row_factory=dict_row``) on the
    ``pg_store`` cloned DB — the Stage-2 replacement for the ``PgLikeConn`` sqlite
    double in tests that build a component directly ON a connection
    (``TypedMemoryStore(conn, …)`` / ``MemoryStore(conn, …)`` /
    ``KnowledgeIngestor(conn, …)`` / ``PgVectorBackend(conn)``).

    Matches ``PgStore._conn`` (db_pool.py) which uses ``dict_row``, so the
    components' ``with conn.cursor() as cur`` + ``row["col"]`` reads work unchanged.
    The SAME connection is shared by the component AND the test's direct
    setup/inspection SQL (mirrors the old single-sqlite-conn double), giving
    read-your-writes within the test. The full production schema is already
    migrated into the cloned DB, so no manual ``CREATE TABLE`` is needed.

    Dropped after the test (LIFO before ``pg_store`` drops the DB)."""
    import psycopg
    from psycopg.rows import dict_row

    conn = psycopg.connect(pg_store.dsn, row_factory=dict_row)
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 — best-effort; never fail teardown
            pass


@pytest.fixture(autouse=True)
def _pg_flip_per_test_isolation(request, _restore_db_url_env):
    """Q6: on the flip lane, give EACH test its OWN clone of the migrated+seeded
    template as the default DB, so rows written by a prior test in the SAME xdist
    worker cannot contaminate this test's count/list assertions (the per-worker shared
    flip DB was the root of the AssertionError isolation cluster).

    No-op off the flip lane (``AGENTOS_TEST_PG_FLIP`` unset). Skipped when the test
    already takes the per-test ``pg_store``/``_pg_template`` clone (avoids a redundant
    second clone). Restores ``AGENTOS_DB_URL`` + ``app._store`` and drops the clone
    after the test.

    DEPENDS ON ``_restore_db_url_env`` so this SETUP runs after its re-pin of
    ``AGENTOS_DB_URL`` to the per-WORKER DB — otherwise that re-assert clobbered the
    per-test clone URL and every test silently hit the shared, polluted worker DB."""
    if (not _PG_FLIP_ON
            or "pg_store" in request.fixturenames
            or "_pg_template" in request.fixturenames):
        yield
        return
    from services.runtime.store import Store

    _flip_ensure_template()
    admin = _flip_admin_dsn()
    name = f"agentos_flip_{_pg_worker_tag()}_{_uuid_pg.uuid4().hex[:10]}"
    _pg_admin.create_clone(admin, name, _PG_FLIP_TEMPLATE)
    url = _flip_swap(_PG_FLIP_URL, name)
    _pg_mark_clone_migrated(url)
    import services.api.app  # noqa: F401 — 1st import binds _store from env: do it pre-swap
    prev_url = os.environ.get("AGENTOS_DB_URL")
    os.environ["AGENTOS_DB_URL"] = url
    prev_store = prev_executor = None
    _executor_rebound = False
    try:
        import services.api.app as _app_mod
        prev_store = getattr(_app_mod, "_store", None)
        _app_mod._store = Store(url)
        # start_run writes via app._executor, get_run reads via app._store: rebind the
        # executor onto THIS clone too, or run-create lands in the stale per-worker DB
        # (runs_workflow_id_fkey violation, uat scenario_1 test_create_run_and_poll).
        prev_executor = getattr(_app_mod, "_executor", None)
        with contextlib.suppress(Exception):  # executor rebind best-effort
            from services.runtime.executor import Executor
            _app_mod._executor = Executor(_app_mod._store, _app_mod.WORKSPACE_DIR)
            _executor_rebound = True
    except Exception:  # noqa: BLE001 — best-effort rebind; never break test startup
        pass
    try:
        yield
    finally:
        if prev_url is not None:
            os.environ["AGENTOS_DB_URL"] = prev_url
        with contextlib.suppress(Exception):
            import services.api.app as _app_mod
            _app_mod._store = prev_store
            if _executor_rebound:
                _app_mod._executor = prev_executor
        _pg_unbind_kb_settings_from(url)
        _pg_close_pool_for(url)
        _pg_terminate_and_drop(admin, name)


@pytest.fixture
def self_hosted_llm(monkeypatch):
    """Every LLM tier on an internal openai_compat endpoint (the GOV2 personal-data guard
    refuses to publish a PII workflow whose LLM steps run on a non-self-hosted tier)."""
    for tier in ("LIGHT", "STANDARD", "VISION", "GUARD", "HEAVY", "DECISION"):
        monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "openai_compat")
        monkeypatch.setenv(f"LLM_BASE_URL_{tier}", "http://10.1.2.3:8000/v1")
