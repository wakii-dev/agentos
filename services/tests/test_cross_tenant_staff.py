"""spec cross-tenant-staff T-1 — the grant table, the core module and the permission.

Pure tests (no DB): department scope (D-10 / AD-6 / AD-7), the R-1 registry entry, the
R-4 / R-7 sentences. ``*_pg`` tests: real PostgreSQL clone (``pg_conn``) + the in-memory
vault double — grant / revoke / access / record_use, and the AD-9 revoke of the person's
cloned group PATs in the target tenant. Red when reverted:
  * no grant table / migration          → ``test_migration_runs_twice_pg``
  * grant not idempotent / no audit     → ``test_grant_is_idempotent_and_audits_both_tenants_pg``
  * revoke keeps the clone alive (AD-9) → ``test_revoke_revokes_only_that_persons_clones_pg``
  * cache / stale access (D-5)          → ``test_access_states_follow_the_table_pg``
  * works_in still reads group PATs     → ``test_works_in_reads_grants_not_group_pats_pg``
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.workers import cross_tenant_staff as xts

HOME, TARGET, HUB = "fptshop", "long_chau", "frt"
LEAD, PERSON, OTHER = "lead.ams", "monitor.x", "other.y"


# ── pure: departments (D-10, AD-6) ──────────────────────────────────────────

def test_dept_keys_are_lead_role_prefixes():
    assert xts.dept_keys({"ams.lead", "ams.operator"}) == {"ams"}
    assert xts.dept_keys({"finance.tax_lead"}) == {"finance"}  # no finance.lead role (AD-6)
    assert xts.dept_keys({"ams.lead", "hr.lead"}) == {"ams", "hr"}
    assert xts.dept_keys({"kb.lead", "platform.admin", "builder.finance"}) == set()


@pytest.mark.parametrize("person_roles, expected", [
    ({"ams.operator"}, True), ({"ams.approver", "hr.operator"}, True),
    ({"hr.operator"}, False), ({"builder.finance"}, False), (set(), False),
])
def test_ams_lead_scope_is_the_ams_role_prefix(person_roles, expected):
    assert xts.in_scope({"ams.lead"}, False, person_roles) is expected


def test_finance_tax_lead_scope_and_two_lead_union_and_admin():
    assert xts.in_scope({"finance.tax_lead"}, False, {"finance.operator"})
    assert not xts.in_scope({"finance.tax_lead"}, False, {"builder.finance"})
    assert xts.in_scope({"ams.lead", "hr.lead"}, False, {"hr.approver"})
    assert xts.in_scope({"ams.lead", "hr.lead"}, False, {"ams.operator"})
    assert xts.in_scope(set(), True, {"anything.at_all"})
    assert not xts.in_scope({"ams.operator"}, False, {"ams.operator"})  # not a lead


# ── pure: R-1 registry ──────────────────────────────────────────────────────

def test_permission_registered_with_lead_roles_and_no_admin_floor():
    from services.api import permissions as perms
    from services.api.auth import VALID_ROLES

    perm = perms.PERMISSIONS[xts.MANAGE_PERMISSION]
    assert set(perm.default_roles) == {"finance.tax_lead", "hr.lead", "legal.lead",
                                       "ecommerce.lead", "marketing.lead", "ams.lead",
                                       "platform.admin"}
    assert "kb.lead" not in perm.default_roles and not perm.admin_floor
    assert set(perm.default_roles) <= set(VALID_ROLES)


# ── pure: sentences ─────────────────────────────────────────────────────────

def _grant(**kw) -> xts.Grant:
    base = dict(id="xts_1", tenant_id=HOME, person_sub=PERSON, target_tenant=TARGET,
                status="active", dept_key="ams", source="lead", granted_by=LEAD,
                granted_at=None, revoked_by=None, revoked_at=None, revoke_note=None)
    base.update(kw)
    return xts.Grant(**base)


def test_refused_and_revoked_sentences_differ_and_name_the_fix():
    never = xts.refused_message(PERSON, TARGET, HOME)
    assert PERSON in never and TARGET in never and HOME in never
    assert xts.SCREEN_LABEL in never
    at = datetime(2026, 11, 14, 9, 30, tzinfo=timezone.utc)
    gone = xts.revoked_message(_grant(status="revoked", revoked_by=LEAD, revoked_at=at,
                                      revoke_note="hết dự án"))
    assert "đã bị gỡ quyền" in gone and LEAD in gone and "2026-11-14" in gone
    assert "hết dự án" in gone and gone != never
    found = xts.Access("revoked", _grant(status="revoked", revoked_by=LEAD))
    assert xts.denied_message(found, person=PERSON, run_tenant=TARGET,
                              home_tenant=HOME).startswith(f"Anh/chị {PERSON} đã bị gỡ")
    assert xts.denied_message(xts.Access("none"), person=PERSON, run_tenant=TARGET,
                              home_tenant=HOME) == never


def test_grant_to_dict_is_json_safe():
    at = datetime(2026, 11, 14, tzinfo=timezone.utc)
    assert json.loads(json.dumps(_grant(granted_at=at).to_dict()))["granted_at"].startswith(
        "2026-11-14")


# ── PG ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def db(pg_conn):
    from services.runtime.migrations.cross_tenant_staff import apply_postgres

    from ._mcp_credentials_support import seed

    seed(pg_conn)  # mcp hub + credentials DDL, a tracker server in fptshop
    apply_postgres(pg_conn)
    return pg_conn


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _audits(conn, event: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id, actor, payload_json FROM audit_events "
                    "WHERE event_type = %s ORDER BY id", (event,))
        return [dict(r) for r in cur.fetchall()]


def _cred(conn, *, tenant: str, owner: str, group: str | None, cid: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, vault_ref, "
            " expires_at, consent_at, consent_text_version, created_by, group_id) "
            "VALUES (%s, %s, %s, 'tracker', %s, %s, NOW(), 'consent-v1', %s, %s)",
            (cid, tenant, owner, f"vref_{cid}", datetime.now(timezone.utc) + timedelta(days=9),
             owner, group))
    conn.commit()


def _status(conn, cid: str) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM mcp_credentials WHERE id = %s", (cid,))
        return str(cur.fetchone()["status"])


def test_migration_runs_twice_pg(db):
    from services.runtime.migrations.cross_tenant_staff import apply_postgres

    apply_postgres(db)
    apply_postgres(db)
    with db.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'cross_tenant_staff_grants'")
        cols = {r["column_name"] for r in cur.fetchall()}
    assert {"tenant_id", "person_sub", "target_tenant", "status", "dept_key", "source",
            "revoke_note"} <= cols
    assert not any("expir" in c for c in cols)  # D-4: no expiry


def test_grant_is_idempotent_and_audits_both_tenants_pg(db):
    first, created = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                               actor=LEAD, dept_key="ams")
    again, created_again = xts.grant(db, home_tenant=HOME, person_sub=PERSON,
                                     target_tenant=TARGET, actor=LEAD, dept_key="ams")
    assert created and not created_again and again.id == first.id
    assert first.id.startswith("xts_") and first.status == "active" and first.source == "lead"
    rows = _audits(db, "people.cross_tenant.granted")
    assert sorted(r["tenant_id"] for r in rows) == [HOME, TARGET]  # once, both tenants
    assert all(r["payload_json"]["grant_id"] == first.id for r in rows)


@pytest.mark.parametrize("target, code", [(HOME, "home_tenant"), (HUB, "hub_tenant"),
                                          ("no_such_tenant", "unknown_tenant")])
def test_grant_refuses_home_hub_and_unknown_pg(db, target, code):
    with pytest.raises(xts.GrantRefused) as caught:
        xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=target, actor=LEAD)
    assert caught.value.code == code


def test_access_states_follow_the_table_pg(db, vault):
    assert xts.access(db, person_sub=PERSON, target_tenant=TARGET).state == "none"
    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    assert xts.access(db, person_sub=PERSON, target_tenant=TARGET).active
    assert xts.target_tenants(db, person_sub=PERSON) == [TARGET]
    revoked, _ = xts.revoke(db, vault, home_tenant=HOME, grant_id=g.id, actor=LEAD,
                            note="xong việc")
    found = xts.access(db, person_sub=PERSON, target_tenant=TARGET)
    assert found.state == "revoked" and found.grant.revoked_by == LEAD
    assert found.grant.revoke_note == "xong việc" and xts.target_tenants(
        db, person_sub=PERSON) == []
    again, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                         actor=LEAD)  # re-grant after revoke = a NEW row
    assert again.id != g.id and xts.access(db, person_sub=PERSON, target_tenant=TARGET).active
    assert len(_audits(db, "people.cross_tenant.revoked")) == 2
    listed = xts.list_for_lead(db, home_tenant=HOME, people=[PERSON, OTHER])
    assert [x.status for x in listed[PERSON]] == ["active", "revoked"] and listed[OTHER] == []


def test_revoke_of_another_tenants_grant_is_unknown_pg(db, vault):
    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    with pytest.raises(xts.GrantRefused) as caught:
        xts.revoke(db, vault, home_tenant=TARGET, grant_id=g.id, actor=LEAD)
    assert caught.value.code == "unknown_grant"


def test_revoke_revokes_only_that_persons_clones_pg(db, vault):
    """AD-9 / R-13 (4): the person's group-PAT clone in the target tenant is revoked; their
    home PAT, another person's clone and an ordinary (non-group) PAT are untouched."""
    _cred(db, tenant=HOME, owner=PERSON, group="mcpg_x", cid="mcpc_home")
    _cred(db, tenant=TARGET, owner=PERSON, group="mcpg_x", cid="mcpc_clone")
    _cred(db, tenant=TARGET, owner=OTHER, group="mcpg_y", cid="mcpc_other")
    _cred(db, tenant=TARGET, owner=PERSON, group=None, cid="mcpc_own_here")
    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    _, revoked = xts.revoke(db, vault, home_tenant=HOME, grant_id=g.id, actor=LEAD)
    assert [r["id"] for r in revoked] == ["mcpc_clone"]
    assert _status(db, "mcpc_clone") == "revoked"
    for cid in ("mcpc_home", "mcpc_other", "mcpc_own_here"):
        assert _status(db, cid) == "active", cid


def test_revoke_unbinds_target_workers_from_the_home_pat_pg(db, vault):
    _cred(db, tenant=HOME, owner=PERSON, group=None, cid="mcpc_home")
    with db.cursor() as cur:
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub) "
                    "VALUES ('wk_lc', %s, 'LC', %s)", (TARGET, LEAD))
    db.commit()
    vault.bind_worker("vref_mcpc_home", "wk_lc", bound_by="xts:any")
    vault.bind_worker("vref_mcpc_home", "wk_cred_test", bound_by=PERSON)  # a home worker
    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    xts.revoke(db, vault, home_tenant=HOME, grant_id=g.id, actor=LEAD)
    assert vault.bound_workers("vref_mcpc_home") == ["wk_cred_test"]


def test_record_use_writes_one_event_and_counts_pg(db):
    from services.runtime.metrics.ops_metrics import CROSS_TENANT_STAFF_USE_TOTAL

    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    metric = CROSS_TENANT_STAFF_USE_TOTAL.labels(kind="pat", outcome="used")
    before = metric._value.get()
    xts.record_use(db, grant=g, kind="pat", run_id=None, step_id="s1", server_key="jira",
                   tool_name="add_comment")
    rows = _audits(db, "people.cross_tenant.used")
    assert len(rows) == 1 and rows[0]["tenant_id"] == TARGET
    assert rows[0]["payload_json"] == {
        "grant_id": g.id, "person_sub": PERSON, "home_tenant": HOME, "server_key": "jira",
        "tool_name": "add_comment", "kind": "pat", "run_id": None, "step_id": "s1"}
    assert metric._value.get() == before + 1


def test_last_used_is_the_newest_use_of_that_grant_pg(db, vault):
    """OQ-12: ``last_used_at`` = newest ``people.cross_tenant.used`` of THAT grant id (read
    from the audit trail); never-used ⇒ None; another grant's use never leaks in."""
    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    other, _ = xts.grant(db, home_tenant=HOME, person_sub=OTHER, target_tenant=TARGET,
                         actor=LEAD)
    assert xts.list_for_lead(db, home_tenant=HOME, people=[PERSON])[PERSON][0].last_used_at \
        is None
    for step in ("s1", "s2"):  # two calls ⇒ two events, the newest wins
        xts.record_use(db, grant=g, kind="pat", run_id=None, step_id=step, server_key="jira",
                       tool_name="add_comment")
    with db.cursor() as cur:
        cur.execute("SELECT MAX(created_at) AS at FROM audit_events WHERE event_type = "
                    "'people.cross_tenant.used' AND payload_json->>'grant_id' = %s", (g.id,))
        newest = cur.fetchone()["at"]
    listed = xts.list_for_lead(db, home_tenant=HOME, people=[PERSON, OTHER])
    assert listed[PERSON][0].last_used_at == newest
    assert listed[PERSON][0].to_dict()["last_used_at"] == newest.isoformat()
    assert listed[OTHER][0].id == other.id and listed[OTHER][0].last_used_at is None
    revoked, _ = xts.revoke(db, vault, home_tenant=HOME, grant_id=g.id, actor=LEAD)
    again = xts.list_for_lead(db, home_tenant=HOME, people=[PERSON])[PERSON][0]
    assert again.status == "revoked" and again.last_used_at == newest  # history stays


def test_works_in_reads_grants_not_group_pats_pg(db, vault):
    from services.runtime.tools.mcp_credentials_group import works_in_tenant

    _cred(db, tenant=TARGET, owner=PERSON, group="mcpg_x", cid="mcpc_clone")
    assert not works_in_tenant(db, sub=PERSON, tenant_id=TARGET)  # group PAT alone: no
    g, _ = xts.grant(db, home_tenant=HOME, person_sub=PERSON, target_tenant=TARGET,
                     actor=LEAD)
    assert works_in_tenant(db, sub=PERSON, tenant_id=TARGET)
    xts.revoke(db, vault, home_tenant=HOME, grant_id=g.id, actor=LEAD)
    assert not works_in_tenant(db, sub=PERSON, tenant_id=TARGET)
