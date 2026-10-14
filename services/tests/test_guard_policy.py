"""Guard policy migration + store (spec ``llm-guardrails`` T-1, R-2). PG lane.

Runs ONLY when ``AGENTOPS_TEST_PG_URL`` is set (``bash tmp/pgtest.sh …``). Each
test gets a UNIQUELY-named throwaway database that is dropped in teardown — no
shared schema is ever mutated. The guard tables are standalone, so the fixture
applies only ``guard_tables.apply_postgres`` (fast + isolated), twice, to prove
idempotency.
"""
from __future__ import annotations

import os
import uuid

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None

pytestmark = pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — guard policy PG tests skipped",
)


def _split_dsn(dsn: str) -> tuple[str, str]:
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


@pytest.fixture
def pg_conn():
    """Throwaway DB + a dict_row connection with the guard schema applied."""
    from psycopg.rows import dict_row

    from services.runtime import sot_cache
    from services.runtime.migrations.guard_tables import apply_postgres

    admin_dsn, base = _split_dsn(_PG_URL or "")
    dbname = f"agentops_test_guard_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        admin.close()

    conn = psycopg.connect(f"{base}/{dbname}", row_factory=dict_row)
    try:
        apply_postgres(conn)
        apply_postgres(conn)  # idempotent — a second apply is a clean no-op
        sot_cache.clear_all()  # no L1 bleed from another test in this process
        yield conn
    finally:
        conn.close()
        sot_cache.clear_all()
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


# ── migration ────────────────────────────────────────────────────────────────

def test_migration_creates_tables_and_seeds_default(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.guard_policy') AS p, "
                    "to_regclass('public.guard_event') AS e")
        row = cur.fetchone()
        assert row["p"] is not None and row["e"] is not None

        cur.execute("SELECT tenant_id, surface, version, categories, allow_examples, "
                    "fail_closed, support_contact FROM guard_policy "
                    "WHERE tenant_id IS NULL AND surface = '*'")
        seed = cur.fetchone()
    assert seed is not None, "platform default policy was not seeded"
    assert seed["tenant_id"] is None and seed["surface"] == "*"
    assert seed["version"] == 1
    assert seed["fail_closed"] is True
    assert seed["support_contact"] == "AIX"
    # The 8 proven bake-off categories, with per-category action + describe.
    cats = seed["categories"]
    assert set(cats) == {"politics", "religion", "sexual", "violence", "illegal",
                         "hate", "self_harm", "jailbreak"}
    for name, spec in cats.items():
        assert spec["action"] in ("block", "allow", "escalate")
        assert spec["describe"]
    assert cats["self_harm"]["action"] == "escalate"
    assert isinstance(seed["allow_examples"], list) and seed["allow_examples"]


def test_rls_policies_exist(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT tablename, policyname FROM pg_policies "
                    "WHERE tablename IN ('guard_policy', 'guard_event')")
        policies = {(r["tablename"], r["policyname"]) for r in cur.fetchall()}
    assert ("guard_policy", "guard_policy_tenant") in policies
    assert ("guard_event", "guard_event_tenant") in policies


def test_seed_is_not_duplicated_on_reapply(pg_conn):
    from services.runtime.migrations.guard_tables import apply_postgres

    apply_postgres(pg_conn)  # a third apply
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM guard_policy "
                    "WHERE tenant_id IS NULL AND surface = '*'")
        assert pg_conn is not None
        assert cur.fetchone()["n"] == 1


# ── store resolution ───────────────────────────────────────────────────────────

def test_get_default_policy_resolves_to_seed(pg_conn):
    from services.runtime.ai.guard.policy_store import get_guard_policy

    pol = get_guard_policy(pg_conn, "fptshop", "kb")
    assert pol["version"] == 1          # from the DB seed, not the fixture (which is 0)
    assert pol["fail_closed"] is True
    assert pol["support_contact"] == "AIX"
    assert set(pol["categories"]) == {"politics", "religion", "sexual", "violence",
                                       "illegal", "hate", "self_harm", "jailbreak"}


def test_tenant_surface_override_beats_default(pg_conn):
    from services.runtime.ai.guard.policy_store import get_guard_policy, update_guard_policy

    update_guard_policy(
        pg_conn, tenant_id="fptshop", surface="kb",
        categories={"politics": {"action": "block", "describe": "custom"}},
        allow_examples=["ví dụ riêng"], fail_closed=False,
        support_contact="HR-FPTShop", updated_by="tester",
    )
    # The overriding tenant+surface gets its own policy …
    mine = get_guard_policy(pg_conn, "fptshop", "kb")
    assert set(mine["categories"]) == {"politics"}
    assert mine["fail_closed"] is False
    assert mine["support_contact"] == "HR-FPTShop"
    # … another tenant on the same surface still gets the platform default.
    other = get_guard_policy(pg_conn, "longchau", "kb")
    assert set(other["categories"]) == {"politics", "religion", "sexual", "violence",
                                        "illegal", "hate", "self_harm", "jailbreak"}
    assert other["support_contact"] == "AIX"


def test_per_surface_default_beats_wildcard(pg_conn):
    from services.runtime.ai.guard.policy_store import get_guard_policy, update_guard_policy

    # A platform (NULL tenant) default scoped to the 'kb' surface specifically.
    update_guard_policy(
        pg_conn, tenant_id=None, surface="kb",
        categories={"sexual": {"action": "block", "describe": "kb-only"}},
        allow_examples=[], updated_by="tester",
    )
    kb = get_guard_policy(pg_conn, "fptshop", "kb")
    assert set(kb["categories"]) == {"sexual"}      # the per-surface default
    # A different surface still falls through to the '*' wildcard seed.
    teams = get_guard_policy(pg_conn, "fptshop", "teams_chat")
    assert len(teams["categories"]) == 8


def test_update_bumps_version_and_is_live_immediately(pg_conn):
    from services.runtime.ai.guard.policy_store import get_guard_policy, update_guard_policy

    r1 = update_guard_policy(
        pg_conn, tenant_id="fptshop", surface="kb",
        categories={"politics": {"action": "block", "describe": "v1"}},
        allow_examples=[], updated_by="tester",
    )
    assert r1["version"] == 1
    r2 = update_guard_policy(
        pg_conn, tenant_id="fptshop", surface="kb",
        categories={"politics": {"action": "block", "describe": "v2"}},
        allow_examples=[], updated_by="tester",
    )
    assert r2["version"] == 2
    # invalidate ran after commit → the next read reflects v2, no TTL wait.
    live = get_guard_policy(pg_conn, "fptshop", "kb")
    assert live["version"] == 2
    assert live["categories"]["politics"]["describe"] == "v2"


def test_archived_policy_falls_through_to_default(pg_conn):
    from services.runtime.ai.guard.policy_store import get_guard_policy, update_guard_policy

    update_guard_policy(
        pg_conn, tenant_id="fptshop", surface="kb",
        categories={"politics": {"action": "block", "describe": "x"}},
        allow_examples=[], updated_by="tester",
    )
    # Soft-delete the override (status column).
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE guard_policy SET status = 'archived' "
                    "WHERE tenant_id = 'fptshop' AND surface = 'kb'")
    pg_conn.commit()
    from services.runtime import sot_cache
    sot_cache.clear_all()  # out-of-band write → clear the resolver cache
    pol = get_guard_policy(pg_conn, "fptshop", "kb")
    assert len(pol["categories"]) == 8  # resolver ignores archived → platform default


def test_guard_event_insert_round_trips(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO guard_event (tenant_id, surface, direction, category, action, "
            "source, text_redacted, model, latency_ms, turn_id, policy_version) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            ("fptshop", "kb", "input", "politics", "block", "model",
             "«redacted»", "gemma4:e4b", 730, "turn-1", 1),
        )
        new_id = cur.fetchone()["id"]
        cur.execute("SELECT direction, action, source, status FROM guard_event WHERE id = %s",
                    (new_id,))
        row = cur.fetchone()
    pg_conn.commit()
    assert row["direction"] == "input" and row["action"] == "block"
    assert row["source"] == "model" and row["status"] == "active"


@pytest.mark.parametrize("bad", [
    ("input", "block", "nope"),       # bad source
    ("sideways", "block", "model"),   # bad direction
    ("input", "banish", "model"),     # bad action
])
def test_guard_event_check_constraints_reject_bad_vocab(pg_conn, bad):
    direction, action, source = bad
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO guard_event (tenant_id, surface, direction, action, source) "
                "VALUES (%s,%s,%s,%s,%s)",
                ("fptshop", "kb", direction, action, source),
            )
    pg_conn.rollback()


def test_fixture_default_is_strict(pg_conn):
    """The code-side fallback (no DB) is itself a complete, strict policy."""
    from services.runtime.ai.guard.policy_store import default_policy

    pol = default_policy()
    assert pol["fail_closed"] is True
    assert pol["support_contact"] == "AIX"
    assert pol["version"] == 0  # 0 marks the fixture fallback (DB seed is ≥ 1)
    assert len(pol["categories"]) == 8


def test_seed_owned_default_follows_the_fixture_but_admin_edits_win(pg_conn):
    """A git-reviewed fixture change refreshes a seed-owned default (version bump);
    an admin-edited default is never overwritten by a boot."""
    from psycopg.types.json import Json

    from services.runtime.migrations import guard_tables

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE guard_policy SET allow_examples = %s "
                    "WHERE tenant_id IS NULL AND surface = '*'", (Json(["stale"]),))
        cur.execute("SELECT version FROM guard_policy WHERE tenant_id IS NULL AND surface='*'")
        before = cur.fetchone()["version"]
    pg_conn.commit()
    guard_tables.apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT version, allow_examples FROM guard_policy "
                    "WHERE tenant_id IS NULL AND surface='*'")
        row = cur.fetchone()
    assert row["version"] == before + 1 and row["allow_examples"] != ["stale"]

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE guard_policy SET allow_examples = %s, updated_by = 'admin.platform' "
                    "WHERE tenant_id IS NULL AND surface = '*'", (Json(["by admin"]),))
    pg_conn.commit()
    guard_tables.apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT allow_examples FROM guard_policy WHERE tenant_id IS NULL AND surface='*'")
        assert cur.fetchone()["allow_examples"] == ["by admin"]
