"""spec cross-tenant-staff T-11 / R-13 — self-ticked group PATs → grants ``source='migration'``.

Pure: the plan (directory stubbed, rows from a fake cursor). ``*_pg``: real PostgreSQL clone —
apply twice (idempotent), dry run writes nothing, a directory fault stops BEFORE any write.
Red when reverted:
  * not idempotent / wrong rows → ``test_apply_twice_creates_once_pg``
  * silent skip                 → ``test_plan_reports_every_skip_with_its_reason``
  * half-written on outage      → ``test_directory_down_writes_nothing_pg``
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.workers import cross_tenant_staff_backfill as bf

X, Y, Z, GONE = "x.ams", "y.ams", "z.ams", "left.company"


class _Cur:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *_a):
        pass

    def fetchall(self):
        return self.rows


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self):
        return _Cur(self.rows)


def _r(owner, tenant, group):
    return {"owner_sub": owner, "tenant_id": tenant, "group_id": group}


HOMES = {X: ({"ams.operator"}, "fptshop"), Y: ({"ams.operator"}, "long_chau"),
         Z: ({"ams.operator"}, "")}


def test_plan_reads_the_old_predicate_only():
    sql = bf._WORKS_IN_SQL
    assert "group_id IS NOT NULL" in sql and "status = 'active'" in sql
    assert "expires_at > NOW()" in sql and "credential_kind = 'pat'" in sql


def test_plan_reports_every_skip_with_its_reason():
    rows = [_r(X, "fptshop", "g1"), _r(X, "long_chau", "g1"), _r(X, "frt", "g1"),
            _r(Y, "fptshop", "g2"),                        # home long_chau ∉ group
            _r(Z, "fptshop", "g3"), _r(Z, "long_chau", "g3"),  # empty chain
            _r(GONE, "fptshop", "g4"), _r(GONE, "long_chau", "g4")]
    planned = bf.plan(_Conn(rows), HOMES.get)
    assert planned["grants"] == [(X, "fptshop", "long_chau")]  # never home, never frt
    assert planned["skipped"] == {"home_not_in_group": [f"{Y}:g2"],
                                  "no_home_tenant": [Z], "not_in_directory": [GONE]}


def test_plan_lists_people_only_an_admin_will_see():
    """OQ-11 (B 2026-11-14): a converted row of a person with no <dept>.* role of any lead
    department is admin-only — the report names them. A skipped person is never listed."""
    homes = {**HOMES, "builder.x": ({"builder.finance"}, "fptshop"),
             "norole.x": (set(), "fptshop"), "hr.x": ({"hr.operator"}, "fptshop")}
    rows = [_r(p, t, f"g_{p}") for p in ("builder.x", "norole.x", "hr.x", X)
            for t in ("fptshop", "long_chau")] + [_r(GONE, "fptshop", "g9"),
                                                  _r(GONE, "long_chau", "g9")]
    planned = bf.plan(_Conn(rows), homes.get)
    assert planned["admin_only"] == ["builder.x", "norole.x"]
    assert len(planned["grants"]) == 4  # admin-only people still get their row


def test_main_prints_the_admin_only_list(monkeypatch, capsys):
    from contextlib import contextmanager

    from services.runtime.knowledge import kb_reingest
    from services.runtime.workers import cross_tenant_staff as xts

    @contextmanager
    def _connection():
        yield _Conn([_r("builder.x", "fptshop", "g1"), _r("builder.x", "long_chau", "g1")])

    monkeypatch.setattr(kb_reingest, "connection", _connection)
    monkeypatch.setattr(xts, "home_identity", lambda sub: ({"builder.finance"}, "fptshop"))
    assert bf.main([]) == 0  # dry run
    out = capsys.readouterr().out
    assert '"admin_only": [\n    "builder.x"' in out
    assert "chỉ platform.admin thấy/gỡ được" in out and out.rstrip().endswith("builder.x")


def test_dry_run_writes_nothing(monkeypatch):
    from services.runtime.workers import cross_tenant_staff as xts

    monkeypatch.setattr(xts, "grant", lambda *a, **k: pytest.fail("dry run wrote"))
    report = bf.backfill(_Conn([_r(X, "fptshop", "g1"), _r(X, "long_chau", "g1")]),
                         HOMES.get, apply=False)
    assert report["planned"] == 1 and report["created"] == 0 and not report["apply"]


# ── PG ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def db(pg_conn):
    from services.runtime.migrations.cross_tenant_staff import apply_postgres

    from ._mcp_credentials_support import seed

    seed(pg_conn)
    apply_postgres(pg_conn)
    return pg_conn


def _cred(conn, cid, owner, tenant, group, status="active"):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, vault_ref, "
            " expires_at, consent_at, consent_text_version, created_by, group_id, status) "
            "VALUES (%s, %s, %s, 'tracker', %s, %s, NOW(), 'consent-v1', %s, %s, %s)",
            (cid, tenant, owner, f"vref_{cid}",
             datetime.now(timezone.utc) + timedelta(days=9), owner, group, status))
    conn.commit()


def _grants(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id, person_sub, target_tenant, source, granted_by, dept_key, "
                    "status FROM cross_tenant_staff_grants ORDER BY person_sub, target_tenant")
        return [dict(r) for r in cur.fetchall()]


def test_apply_twice_creates_once_pg(db):
    _cred(db, "c1", X, "fptshop", "g1")
    _cred(db, "c2", X, "long_chau", "g1")
    _cred(db, "c3", Y, "long_chau", "g2")
    _cred(db, "c4", Y, "fptshop", "g2", status="revoked")   # not live ⇒ not converted
    first = bf.backfill(db, HOMES.get, apply=True)
    again = bf.backfill(db, HOMES.get, apply=True)
    assert (first["created"], again["created"], again["existing"]) == (1, 0, 1)
    assert _grants(db) == [{"tenant_id": "fptshop", "person_sub": X,
                            "target_tenant": "long_chau", "source": "migration",
                            "granted_by": "system:migration", "dept_key": "",
                            "status": "active"}]
    with db.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM audit_events "
                    "WHERE event_type = 'people.cross_tenant.granted'")
        assert cur.fetchone()["n"] == 2  # home + target, once


def test_dry_run_writes_nothing_pg(db):
    _cred(db, "c1", X, "fptshop", "g1")
    _cred(db, "c2", X, "long_chau", "g1")
    report = bf.backfill(db, HOMES.get, apply=False)
    assert report["pairs"] == [[X, "fptshop", "long_chau"]] and _grants(db) == []


def test_directory_down_writes_nothing_pg(db):
    from services.runtime.keycloak_client import DirectoryUnavailableError

    _cred(db, "c1", X, "fptshop", "g1")
    _cred(db, "c2", X, "long_chau", "g1")
    _cred(db, "c3", Y, "long_chau", "g2")
    _cred(db, "c4", Y, "fptshop", "g2")

    def flaky(sub):
        if sub == Y:
            raise DirectoryUnavailableError("keycloak down")
        return HOMES[sub]

    with pytest.raises(DirectoryUnavailableError):
        bf.backfill(db, flaky, apply=True)
    assert _grants(db) == []  # every lookup happens before the first write
    assert bf.backfill(db, HOMES.get, apply=True)["created"] == 2  # a re-run completes


def test_main_exits_non_zero_when_the_directory_is_down(monkeypatch, capsys):
    from contextlib import contextmanager

    from services.runtime.keycloak_client import DirectoryUnavailableError
    from services.runtime.knowledge import kb_reingest

    @contextmanager
    def _connection():
        yield _Conn([_r(X, "fptshop", "g1")])

    def _down(sub):
        raise DirectoryUnavailableError("keycloak down")

    from services.runtime.workers import cross_tenant_staff as xts

    monkeypatch.setattr(kb_reingest, "connection", _connection)
    monkeypatch.setattr(xts, "home_identity", _down)
    assert bf.main([]) == 1 and "directory_unavailable" in capsys.readouterr().out


def test_plan_takes_the_home_from_the_chain_group_not_the_attribute(monkeypatch):
    """#2070: the backfill's directory (``home_identity`` → ``_current_identity``) applies the
    login rule. Group only ⇒ planned; attribute only ⇒ no home; two chain groups ⇒ no home."""
    import contextlib

    import services.runtime.keycloak_client as kc
    from services.runtime import dataset_read_access as dra
    from services.tests._directory_seam import ChainDirectory

    users = {"u1": {"username": "sso.only", "enabled": True},
             "u2": {"username": "attr.only", "enabled": True,
                    "attributes": {"chain": ["fptshop"]}},
             "u3": {"username": "two.chains", "enabled": True,
                    "attributes": {"chain": ["fptshop"]}}}
    client = ChainDirectory(users, {"u1": ["/chains/fptshop"], "u2": ["/kb/ams/author"],
                                    "u3": ["/chains/fptshop", "/chains/long_chau"]})
    client.get_user_realm_roles = lambda uid: [{"name": "ams.operator"}]
    by_name = {u["username"]: {"id": uid, **u} for uid, u in users.items()}
    monkeypatch.setattr(kc, "find_enabled_user", by_name.get)
    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: client)
    monkeypatch.setattr(kc, "directory_errors", contextlib.nullcontext)
    from services.api import _admin_users_roles

    monkeypatch.setattr(_admin_users_roles, "resolve_namespaces", lambda c: None)
    monkeypatch.setattr(_admin_users_roles, "read_app_roles", lambda c, uid, ns: [])
    rows = [_r(p, t, f"g_{p}") for p in by_name for t in ("fptshop", "long_chau")]
    planned = bf.plan(_Conn(rows), dra._current_identity)
    assert planned["grants"] == [("sso.only", "fptshop", "long_chau")]
    assert planned["skipped"] == {"no_home_tenant": ["attr.only", "two.chains"]}
