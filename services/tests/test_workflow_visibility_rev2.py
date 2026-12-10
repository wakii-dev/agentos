"""Spec ``kb-chat-intent-access`` Rev 2 — R-7 (who SEES a workflow) and R-9 (who may
START one), ``runtime/workers/membership_access``.

Two lanes:

* ``test_pure_*`` — no DB: SQL fragment shape, admin short-circuits, the R-9 branch
  order (run with ``--noconftest -k "not pg"``).
* ``test_pg_*`` — the rule is SQL (``EXISTS``, ``ANY(...::text[])``), so the truth table
  runs on real PostgreSQL (rules P3.2), through the real route handlers for list/get.

Truth table: principals {admin, owner, explicit member, runs.trigger non-member,
tenant.member only} × workers {none, no roster, roster hr role, roster tenant.member
role, roster approver-only} × {list, get, may_trigger}. Each cell is RED when its
branch leaves the rule (owner clause, assignment clause, runner-role filter, AD-8).
"""
from __future__ import annotations

import asyncio
import re

import pytest

from services.runtime.workers import membership as mb
from services.runtime.workers import membership_access as ma

TENANT = "long_chau"


class P:
    """Principal stand-in (the attributes ``membership`` reads)."""

    def __init__(self, sub, roles=("tenant.member",), *, departments=(), is_admin=False):
        self.username = sub
        self.roles = tuple(roles)
        self.departments = tuple(departments)
        self.is_admin = is_admin
        self.tenant_id = TENANT


# ── pure lane ────────────────────────────────────────────────────────────────

def _named_params(sql: str) -> set[str]:
    return set(re.findall(r"%\((\w+)\)s", sql))


def test_pure_owner_predicate_matches_the_context_rule_and_refuses_a_blank_subject():
    sql = ma.owner_predicate("x")
    assert "x.owner_sub = %(wm_sub)s" in sql
    assert "coalesce(x.owner_sub, '') = '' AND x.created_by = %(wm_sub)s" in sql
    assert sql.startswith("(%(wm_sub)s <> ''")  # blank sub owns nothing
    assert _named_params(sql) == {"wm_sub"}


def test_pure_explicit_member_predicate_counts_only_runner_rows():
    """RED when ``approver`` becomes a runner (AD-8) or an atom is dropped."""
    sql = ma.explicit_member_predicate("w")
    assert sql.count("m.role IN ('owner', 'user')") == 3
    assert "approver" not in sql
    for kind in ("'user'", "'org_unit'", "'role'"):
        assert f"m.member_kind = {kind}" in sql
    assert "m.worker_id = w.worker_id" in sql and "m.revoked_at IS NULL" in sql
    assert _named_params(sql) <= set(mb.ASSIGNMENT_PARAM_KEYS)


def test_pure_runner_roles_are_a_strict_subset_of_the_roster_vocabulary():
    from services.runtime.migrations.worker_members import MEMBER_ROLES

    assert set(ma.RUNNER_MEMBER_ROLES) < set(MEMBER_ROLES)
    assert "approver" not in ma.RUNNER_MEMBER_ROLES


def test_pure_visible_sql_is_one_named_param_statement_with_both_clauses():
    for one in (False, True):
        sql = ma._visible_sql(one=one)
        assert ma.owner_predicate("w") in sql and mb.assignment_predicate("w") in sql
        assert "?" not in sql  # named params only — never mixed with paginate_query's ``?``
        extra = {"wm_tenant"} | ({"wm_wf"} if one else set())
        assert _named_params(sql) <= set(mb.ASSIGNMENT_PARAM_KEYS) | extra


def test_pure_admin_needs_no_filter_and_touches_no_db():
    admin = P("root", roles=("platform.admin",))
    assert ma.visible_workflow_ids(object(), admin, tenant_id=TENANT) is None
    assert ma.workflow_visible(object(), admin, "wf_any", tenant_id=TENANT) is True


def test_pure_with_runs_trigger_the_old_assignment_decision_decides(monkeypatch):
    """With ``runs.trigger`` the decision IS ``_assignment_decision`` (not ``may_run``:
    Stage 2 makes ``may_run`` delegate here, so calling it back would recurse)."""
    sentinel = mb.Decision(True, "legacy_no_roster", worker_id="wk")
    monkeypatch.setattr(mb, "has_permission", lambda p, k=mb.PERMISSION_RUN_TRIGGER: True)
    monkeypatch.setattr(mb, "_assignment_decision", lambda t, p, row: sentinel)
    monkeypatch.setattr(mb, "may_run", lambda *a: pytest.fail("may_run must not be called"))
    assert ma.may_trigger(object(), P("a"), {"worker_id": "wk"}) is sentinel


@pytest.mark.parametrize("row", [{"worker_id": ""}, {"worker_id": None},
                                 {"worker_id": "wk", "ephemeral": True}])
def test_pure_without_runs_trigger_no_worker_or_ephemeral_is_denied(monkeypatch, row):
    monkeypatch.setattr(mb, "has_permission", lambda p, k=mb.PERMISSION_RUN_TRIGGER: False)
    monkeypatch.setattr(mb, "fetch_one", lambda *a: pytest.fail("no probe expected"))
    d = ma.may_trigger(object(), P("a"), row)
    assert not d and d.via == "no_permission"


@pytest.mark.parametrize("atom,via", [("user_member", "explicit_user"),
                                      ("unit_member", "explicit_org_unit"),
                                      ("role_member", "explicit_role"),
                                      (None, "no_permission")])
def test_pure_without_runs_trigger_an_explicit_runner_row_decides(monkeypatch, atom, via):
    monkeypatch.setattr(mb, "has_permission", lambda p, k=mb.PERMISSION_RUN_TRIGGER: False)
    monkeypatch.setattr(mb, "assignment_params",
                        lambda t, p, tenant_id: {"wm_sub": "a", "wm_units": [],
                                                 "wm_roles": [], "wm_bypass": False})
    seen = {}

    def fake_fetch_one(target, sql, params):
        seen["sql"], seen["params"] = sql, params
        return {k: (k == atom) for k in ("user_member", "unit_member", "role_member")}

    monkeypatch.setattr(mb, "fetch_one", fake_fetch_one)
    d = ma.may_trigger(object(), P("a"), {"worker_id": "wk_1", "tenant_id": TENANT})
    assert d.allowed is (atom is not None) and d.via == via
    assert "m.role IN ('owner', 'user')" in seen["sql"]
    assert seen["params"]["wm_worker_id"] == "wk_1"


# ── PG lane: the truth table ─────────────────────────────────────────────────

ADMIN = P("admin.x", roles=("platform.admin",))
OWNER = P("owner.x")
MEMBER = P("member.x")
TRIGGER = P("trigger.x", roles=("finance.operator",))  # runs.trigger, no tenant.member
PLAIN = P("plain.x")
PRINCIPALS = {"admin": ADMIN, "owner": OWNER, "member": MEMBER, "trigger": TRIGGER,
              "plain": PLAIN}

# scenario → roster rows (member_kind, member_ref, role); None = no worker at all.
SCENARIOS = {
    "no_worker": None,
    "no_roster": [],
    "roster_hr": [("role", "hr.operator", "user"), ("user", "member.x", "user")],
    "roster_tenant_member": [("role", "tenant.member", "user")],
    "roster_approver_only": [("role", "tenant.member", "approver"),
                             ("user", "member.x", "approver")],
}

#           admin  owner  member trigger plain
VISIBLE = {
    "no_worker":            (1, 1, 1, 1, 1),
    "no_roster":            (1, 1, 1, 1, 1),
    "roster_hr":            (1, 1, 1, 0, 0),
    "roster_tenant_member": (1, 1, 1, 0, 1),
    "roster_approver_only": (1, 1, 1, 0, 1),  # approvers SEE what they approve
}
TRIGGERS = {
    "no_worker":            (1, 0, 0, 1, 0),  # legacy only WITH runs.trigger
    "no_roster":            (1, 0, 0, 1, 0),
    "roster_hr":            (1, 0, 1, 0, 0),
    "roster_tenant_member": (1, 1, 1, 0, 1),  # R-9: explicit role row runs
    "roster_approver_only": (1, 0, 0, 0, 0),  # AD-8: approver does not run
}
CELLS = [(s, name, i) for s in SCENARIOS for i, name in enumerate(PRINCIPALS)]


@pytest.fixture
def world(pg_store, pg_conn):
    """One workflow per scenario (owned by ``owner.x``) + one foreign-tenant workflow."""
    from services.runtime.migrations.worker_members import apply_postgres
    from services.runtime.workers import membership_store as ms

    apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        for scen, rows in SCENARIOS.items():
            wk = None if rows is None else f"wk_{scen}"
            if wk:
                cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, "
                            "visibility, owner_sub) VALUES (%s, %s, %s, 'tenant', %s)",
                            (wk, TENANT, wk, "owner.x"))
            cur.execute("INSERT INTO workflows (id, tenant_id, name, owner_sub, worker_id, "
                        "visibility, status, created_by) VALUES "
                        "(%s, %s, %s, %s, %s, 'tenant', 'published', %s)",
                        (f"wf_{scen}", TENANT, f"wf_{scen}", "owner.x", wk, "owner.x"))
        cur.execute("INSERT INTO workflows (id, tenant_id, name, owner_sub, status) "
                    "VALUES ('wf_foreign', 'fptshop', 'wf_foreign', 'owner.x', 'published')")
    pg_conn.commit()
    for scen, rows in SCENARIOS.items():
        for kind, ref, role in rows or ():
            ms.add_member(pg_conn, worker_id=f"wk_{scen}", member_kind=kind, member_ref=ref,
                          role=role, granted_by="boss", tenant_id=TENANT)
    return pg_store


def _row(scen: str) -> dict:
    rows = SCENARIOS[scen]
    return {"id": f"wf_{scen}", "tenant_id": TENANT,
            "worker_id": "" if rows is None else f"wk_{scen}"}


@pytest.mark.parametrize("scen,name,idx", CELLS)
def test_pg_visible_set_and_single_row_agree_with_the_table(world, pg_conn, scen, name, idx):
    principal = PRINCIPALS[name]
    ids = ma.visible_workflow_ids(pg_conn, principal, tenant_id=TENANT)
    in_set = True if ids is None else f"wf_{scen}" in ids
    assert in_set is bool(VISIBLE[scen][idx]), f"list {scen}/{name}"
    assert ma.workflow_visible(pg_conn, principal, f"wf_{scen}", tenant_id=TENANT) is in_set
    if ids is not None:
        assert "wf_foreign" not in ids  # tenant stays the hard boundary


@pytest.mark.parametrize("scen,name,idx", CELLS)
def test_pg_may_trigger_matches_the_table(world, pg_conn, scen, name, idx):
    d = ma.may_trigger(pg_conn, PRINCIPALS[name], _row(scen))
    assert d.allowed is bool(TRIGGERS[scen][idx]), f"run {scen}/{name}: {d.via}"


def test_pg_explicit_member_predicate_agrees_with_may_trigger_without_permission(world, pg_conn):
    """The set shape and the row shape of R-9's explicit half are ONE rule."""
    for name in ("owner", "member", "plain"):
        principal = PRINCIPALS[name]
        params = mb.assignment_params(pg_conn, principal, tenant_id=TENANT)
        for scen in SCENARIOS:
            sql = (f"SELECT {ma.explicit_member_predicate('w')} AS ok "
                   "FROM workflows w WHERE w.id = %(wf)s")
            said = bool(mb.fetch_one(pg_conn, sql, {**params, "wf": f"wf_{scen}"})["ok"])
            assert said is ma.may_trigger(pg_conn, principal, _row(scen)).allowed, (scen, name)


# ── PG lane: the routes (list / get / _assert_owned / v2 inherit) ────────────

def _principal(p: P):
    from services.api.auth import Principal

    return Principal(username=p.username, email="", name=p.username, roles=list(p.roles),
                     groups=[], tenant_id=TENANT)


def _list(p):
    from services.api import routes_workflows as rw

    env = asyncio.run(rw.list_workflows(page=1, page_size=200, q=None, domains=None,
                                        created_after=None, trigger=None, sort=None, p=p))
    return {w["id"] for w in env["items"]}, env["total"]


@pytest.fixture
def routes(world, monkeypatch):
    from services.api import routes_workflows as rw

    monkeypatch.setattr(rw, "_get_store", lambda: world)
    return rw


@pytest.mark.parametrize("name", [n for n in PRINCIPALS if n != "admin"])
def test_pg_list_route_filters_and_total_counts_only_visible(routes, name):
    idx = list(PRINCIPALS).index(name)
    ids, total = _list(_principal(PRINCIPALS[name]))
    expected = {f"wf_{s}" for s in SCENARIOS if VISIBLE[s][idx]}
    assert ids == expected and total == len(expected)


def test_pg_admin_list_is_unchanged_and_cross_tenant(routes):
    ids, _ = _list(_principal(ADMIN))
    assert {f"wf_{s}" for s in SCENARIOS} | {"wf_foreign"} <= ids


@pytest.mark.parametrize("scen,name,idx", CELLS)
def test_pg_get_route_404_when_hidden(routes, scen, name, idx):
    from services.api.errors import AppException

    p = _principal(PRINCIPALS[name])
    if VISIBLE[scen][idx]:
        assert asyncio.run(routes.get_workflow(f"wf_{scen}", p))["id"] == f"wf_{scen}"
        routes._assert_owned(routes._get_store(), f"wf_{scen}", TENANT,
                             is_admin=p.is_admin, principal=p)
        return
    with pytest.raises(AppException) as exc:
        asyncio.run(routes.get_workflow(f"wf_{scen}", p))
    assert exc.value.definition.status == 404  # AD-7: same 404 as cross-tenant
    with pytest.raises(AppException) as exc:
        routes._assert_owned(routes._get_store(), f"wf_{scen}", TENANT, principal=p)
    assert exc.value.definition.status == 404


def test_pg_assert_owned_without_principal_keeps_tenant_only_behaviour(routes):
    """Callers not yet passing ``principal`` are unchanged (tenant check only)."""
    routes._assert_owned(routes._get_store(), "wf_roster_hr", TENANT)


def test_pg_v2_list_inherits_the_filter(routes, monkeypatch):
    from services.api import routes_runs, routes_v2_workflows as v2

    async def no_runs(**_kw):
        return {"items": []}

    monkeypatch.setattr(routes_runs, "list_runs", no_runs)
    env = asyncio.run(v2.v2_list_workflows(page=1, page_size=200, q=None, domains=None,
                                           created_after=None, trigger=None, sort=None,
                                           p=_principal(PLAIN)))
    ids = {w.get("id") for w in env["items"]}
    assert "wf_roster_hr" not in ids and "wf_roster_tenant_member" in ids
    assert env["total"] == len(ids)
