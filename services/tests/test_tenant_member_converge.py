"""Converge migration for the implicit baseline role (spec
docs/specs/v3-identity-access-layer.html R-1). A DB seeded before ``tenant.member``
existed keeps the old snapshot rows, because the seed uses ON CONFLICT DO NOTHING.
This migration adds the role to NEVER-EDITED baseline rows only.

Runs on a freshly cloned, fully migrated PG DB (``pg_conn``).
"""
from __future__ import annotations

import psycopg
from psycopg.types.json import Json

from services.api.auth import IMPLICIT_ROLES
from services.api.permissions import PERMISSIONS
from services.runtime import migrations
from services.runtime.migrations.rbac_implicit_converge import (
    _baseline_targets,
    converge_implicit_roles,
)

MEMBER = "tenant.member"
BASELINE = {"kb.read", "intent.route", "intent.confirm", "feedback.submit"}


def _row(conn, key: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT roles, updated_by FROM rbac_permissions "
                    "WHERE permission_key = %s", (key,))
        return dict(cur.fetchone())


def _history(conn, key: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM rbac_permissions_history "
                    "WHERE permission_key = %s", (key,))
        return int(cur.fetchone()["n"])


def _set_row(conn, key: str, roles: list[str], updated_by: str) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE rbac_permissions SET roles = %s, updated_by = %s "
                    "WHERE permission_key = %s", (Json(roles), updated_by, key))
    conn.commit()


def _old_snapshot(key: str) -> list[str]:
    """The pre-R-1 seed: the code default without the implicit role."""
    return [r for r in PERMISSIONS[key].default_roles if r not in IMPLICIT_ROLES]


def test_targets_are_read_from_code():
    assert set(_baseline_targets()) == BASELINE
    assert all(v == [MEMBER] for v in _baseline_targets().values())


def test_fresh_db_already_has_baseline_and_is_a_noop(pg_conn):
    for key in BASELINE:
        assert MEMBER in _row(pg_conn, key)["roles"], key
    assert converge_implicit_roles(pg_conn) == 0


def test_old_seed_rows_are_converged_with_audit(pg_conn):
    before = {}
    for key in BASELINE:
        _set_row(pg_conn, key, _old_snapshot(key), "seed")
        before[key] = _history(pg_conn, key)
    assert converge_implicit_roles(pg_conn) == len(BASELINE)
    for key in BASELINE:
        row = _row(pg_conn, key)
        assert row["roles"] == _old_snapshot(key) + [MEMBER], key  # additive, order kept
        assert row["updated_by"] == "seed"
        assert _history(pg_conn, key) == before[key] + 1, key
    # Second run: nothing to do, no extra history.
    assert converge_implicit_roles(pg_conn) == 0
    for key in BASELINE:
        assert _history(pg_conn, key) == before[key] + 1, key


def test_admin_edited_row_is_untouched(pg_conn):
    revoked = _old_snapshot("kb.read")
    _set_row(pg_conn, "kb.read", revoked, "admin.platform")
    _set_row(pg_conn, "intent.route", _old_snapshot("intent.route"), "seed")
    h = _history(pg_conn, "kb.read")
    assert converge_implicit_roles(pg_conn) == 1          # only intent.route
    assert _row(pg_conn, "kb.read") == {"roles": revoked, "updated_by": "admin.platform"}
    assert _history(pg_conn, "kb.read") == h
    assert MEMBER in _row(pg_conn, "intent.route")["roles"]


def test_non_baseline_rows_never_gain_member(pg_conn):
    _set_row(pg_conn, "workers.write", ["finance.operator"], "seed")
    converge_implicit_roles(pg_conn)
    assert MEMBER not in _row(pg_conn, "workers.write")["roles"]


def test_full_migration_converges_and_is_idempotent(pg_store, pg_conn):
    for key in BASELINE:
        _set_row(pg_conn, key, _old_snapshot(key), "seed")
    with psycopg.connect(pg_store.dsn) as conn:   # the deploy gate's default factory
        migrations.apply(conn)
    hist = {k: _history(pg_conn, k) for k in BASELINE}
    for key in BASELINE:
        assert MEMBER in _row(pg_conn, key)["roles"], key
    with psycopg.connect(pg_store.dsn) as conn:
        migrations.apply(conn)
    assert {k: _history(pg_conn, k) for k in BASELINE} == hist


def test_kb_converge_never_removes_a_role_from_a_seeded_row(pg_conn):
    """TD-1211: the R-20 KB converge used to SET roles to exactly the code default, so
    an older pod image (older default) stripped ``tenant.member`` from ``kb.read`` on
    v3 CI. Both converges are additive now: a role the target does not name stays."""
    from services.runtime.migrations._kb_rbac_converge import _converge_kb_permissions

    from services.api.auth import VALID_ROLES
    from services.runtime.migrations._kb_rbac_converge import _hr_target_roles

    # a kb.* key whose code default does NOT grant some valid role
    key, extra = next((k, r) for k in sorted(PERMISSIONS) if k.startswith("kb.")
                      for r in sorted(VALID_ROLES) if r not in _hr_target_roles(k))
    roles = sorted(_hr_target_roles(key)) + [extra]
    _set_row(pg_conn, key, roles, "seed")
    _converge_kb_permissions(pg_conn)
    after = _row(pg_conn, key)["roles"]
    assert set(roles) <= set(after), f"converge removed {set(roles) - set(after)}"


def test_kb_converge_still_adds_missing_default_roles(pg_conn):
    from services.runtime.migrations._kb_rbac_converge import _converge_kb_permissions

    _set_row(pg_conn, "kb.read", _old_snapshot("kb.read"), "seed")
    assert _converge_kb_permissions(pg_conn) >= 1
    assert MEMBER in _row(pg_conn, "kb.read")["roles"]
    assert _converge_kb_permissions(pg_conn) == 0  # idempotent
