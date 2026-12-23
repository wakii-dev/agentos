"""mcp-external-gateway T-6 — the ``external_publish`` guard policy is DATA.

The per-surface layer (``surface_policies.json``) is seeded as its own platform row,
re-seeding is idempotent, and every resolution path (DB row, wildcard row, tenant
override of the wildcard, DB fault) keeps the surface's stricter categories.
"""
from __future__ import annotations

import pytest

from services.runtime import sot_cache
from services.runtime.ai.guard import SURFACE_EXTERNAL_PUBLISH as SURFACE
from services.runtime.ai.guard import policy_store
from services.runtime.migrations import guard_tables

EGRESS_GROUPS = {"confidential", "personal_data", "offensive"}


@pytest.fixture(autouse=True)
def _fresh_cache():
    sot_cache.clear_all()
    yield
    sot_cache.clear_all()


def _rows(conn, surface):
    with conn.cursor() as cur:
        cur.execute("SELECT categories, fail_closed, version FROM guard_policy "
                    "WHERE tenant_id IS NULL AND surface = %s", (surface,))
        return cur.fetchall()


def test_seed_writes_one_external_publish_row_and_is_idempotent(pg_conn):
    guard_tables.apply_postgres(pg_conn)
    guard_tables.apply_postgres(pg_conn)
    rows = _rows(pg_conn, SURFACE)
    assert len(rows) == 1 and rows[0]["fail_closed"] is True
    assert EGRESS_GROUPS <= set(rows[0]["categories"])
    # the shared default keeps every base group and gains none of the egress ones
    star = _rows(pg_conn, "*")[0]["categories"]
    assert set(star) <= set(rows[0]["categories"]) and not EGRESS_GROUPS & set(star)


def test_seeded_row_follows_a_fixture_edit_but_not_an_admin_edit(pg_conn, monkeypatch):
    version = _rows(pg_conn, SURFACE)[0]["version"]
    layers = policy_store.surface_policy_layers()
    layers[SURFACE]["categories"]["spam"] = {"action": "block", "describe": "quảng cáo rác"}
    monkeypatch.setattr(policy_store, "surface_policy_layers", lambda: layers)
    guard_tables.apply_postgres(pg_conn)
    row = _rows(pg_conn, SURFACE)[0]
    assert "spam" in row["categories"] and row["version"] == version + 1
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE guard_policy SET updated_by = 'admin', categories = '{}'::jsonb "
                    "WHERE tenant_id IS NULL AND surface = %s", (SURFACE,))
    pg_conn.commit()
    guard_tables.apply_postgres(pg_conn)
    assert _rows(pg_conn, SURFACE)[0]["categories"] == {}


def test_resolution_uses_the_surface_row(pg_conn):
    pol = policy_store.get_guard_policy(pg_conn, "t-any", SURFACE)
    assert pol["surface"] == SURFACE and EGRESS_GROUPS <= set(pol["categories"])


def test_a_wildcard_row_still_gets_the_surface_layer(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM guard_policy WHERE surface = %s", (SURFACE,))
    pg_conn.commit()
    pol = policy_store.get_guard_policy(pg_conn, "t-any", SURFACE)
    assert EGRESS_GROUPS <= set(pol["categories"]) and pol["fail_closed"] is True


def test_a_tenant_wildcard_override_keeps_the_egress_groups(pg_conn):
    policy_store.update_guard_policy(
        pg_conn, tenant_id="t-lax", surface="*", categories={}, allow_examples=[],
        fail_closed=False, updated_by="admin")
    pol = policy_store.get_guard_policy(pg_conn, "t-lax", SURFACE)
    assert EGRESS_GROUPS <= set(pol["categories"])
    assert pol["fail_closed"] is True  # the layer forbids fail-open on egress
    # other surfaces of that tenant keep the tenant's own (lax) override
    assert policy_store.get_guard_policy(pg_conn, "t-lax", "kb_chat")["categories"] == {}


def test_db_fault_falls_back_to_the_layered_fixture():
    class _Broken:
        def cursor(self):
            raise OSError("db gone")

    pol = policy_store.get_guard_policy(_Broken(), "t-any", SURFACE)
    assert EGRESS_GROUPS <= set(pol["categories"]) and pol["version"] == 0
    assert not EGRESS_GROUPS & set(policy_store.default_policy()["categories"])
