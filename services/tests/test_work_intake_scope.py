"""Spec work-intake D44 / T-34 (#3358) — a lead reads only the tickets of the domains it
leads, in its own tenant, on real PostgreSQL. ONE scope (``listing.team_scope``) serves
``store._load`` (detail, PATCH, files) and ``listing.filters`` (queue, count, export):
``view_all`` ⇒ everything; ``manage`` only ⇒ own tickets + same tenant AND
``submitter_domains`` meets the led domains; no domains ⇒ only ``view_all`` reads."""
from __future__ import annotations

import pytest

import services.runtime.work_intake as wi
from services.runtime.work_intake import lifecycle as lc
from services.runtime.work_intake import listing
from services.runtime.work_intake import store as st

T1, T2 = "t_wi_scope_a", "t_wi_scope_b"
ALICE = st.Viewer(sub="alice", tenant_id=T1)
BOB = st.Viewer(sub="bob", tenant_id=T1)
TEAM = st.Viewer(sub="lead.ai", tenant_id=T2, manage=True, view_all=True)
VIEWER_ALL = st.Viewer(sub="auditor", tenant_id=T2, view_all=True)


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as c:
        for slug, name in ((T1, "Long Châu"), (T2, "FPTShop")):
            pg_store._exec(c, "INSERT INTO tenants (slug, display_name) VALUES (%s, %s) "
                              "ON CONFLICT (slug) DO NOTHING", (slug, name))
    return pg_store


def _row(store, intake_id):
    return st._load(store, intake_id, None)


def _submitted(store, iid):
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET status = 'submitted', submitted_at = now(), "
                       "code = 'OS-' || nextval('work_intake_code_seq') WHERE intake_id = %s",
                    (iid,))

HR_LEAD = st.Viewer(sub="hr.boss", tenant_id=T1, manage=True, lead_domains=frozenset({"hr"}))
HR_LEAD_T2 = st.Viewer(sub="hr.boss2", tenant_id=T2, manage=True,
                       lead_domains=frozenset({"hr"}))
NO_DOMAIN_LEAD = st.Viewer(sub="no.dom", tenant_id=T1, manage=True)


def _team_ticket(store, viewer, domains, title):
    iid = st.create(store, viewer, title=title, workplace_mode="office",
                    submitter_domains=domains)["intake_id"]
    _submitted(store, iid)
    return iid


@pytest.fixture
def scoped(store):
    """hr / finance / no-domain tickets in T1, an hr ticket in T2 (every one submitted)."""
    return {"hr": _team_ticket(store, ALICE, ["hr", "hr", "", "finance_ops"], "việc hr"),
            "fin": _team_ticket(store, BOB, ["finance"], "việc finance"),
            "none": _team_ticket(store, ALICE, [], "việc chưa có mảng"),
            "t2": _team_ticket(store, st.Viewer(sub="hr.op", tenant_id=T2), ["hr"], "việc hr T2")}


def _ids(page):
    return {i["intake_id"] for i in page[0]}


def test_create_freezes_the_submitter_domains_sorted_and_deduplicated(store, scoped):
    assert list(_row(store, scoped["hr"])["submitter_domains"]) == ["finance_ops", "hr"]
    assert list(_row(store, scoped["none"])["submitter_domains"]) == []


def test_a_lead_lists_counts_and_exports_only_its_domain_in_its_tenant(store, scoped):
    # (T1 and T2 tickets alike: the lead's tenant is the second half of the scope)
    assert _ids(listing.list_manage(store, viewer=HR_LEAD)) == {scoped["hr"]}
    assert listing.count_rows(store, viewer=HR_LEAD) == 1
    assert [r["intake_id"] for r in listing.export_rows(store, viewer=HR_LEAD, max_rows=10)] \
        == [scoped["hr"]]
    assert _ids(listing.list_manage(store, viewer=HR_LEAD_T2)) == {scoped["t2"]}
    # the filter the lead picks cannot reach outside the scope
    assert not listing.list_manage(store, viewer=HR_LEAD, tenant_id=T2)[0]


def test_a_lead_cannot_open_a_ticket_outside_its_scope(store, scoped):
    assert st.detail(store, scoped["hr"], HR_LEAD)["intake"]["intake_id"] == scoped["hr"]
    for other in ("fin", "none", "t2"):
        with pytest.raises(wi.WorkIntakeNotFound):
            st.detail(store, scoped[other], HR_LEAD)
        with pytest.raises(wi.WorkIntakeNotFound):  # the team doors share the one rule
            lc.patch(store, HR_LEAD, scoped[other], {"status": "triaging"})
    assert lc.patch(store, HR_LEAD, scoped["hr"], {"status": "triaging"})["status"] == "triaging"


def test_a_lead_without_domains_sees_only_its_own_tickets(store, scoped):
    assert not listing.list_manage(store, viewer=NO_DOMAIN_LEAD)[0]
    for iid in scoped.values():
        with pytest.raises(wi.WorkIntakeNotFound):
            st.detail(store, iid, NO_DOMAIN_LEAD)
    mine = _team_ticket(store, NO_DOMAIN_LEAD, [], "của tôi")
    assert st.detail(store, mine, NO_DOMAIN_LEAD)["intake"]["intake_id"] == mine


def test_view_all_sees_every_tenant_and_the_tickets_without_domains(store, scoped):
    every = _ids(listing.list_manage(store, viewer=VIEWER_ALL))
    assert every == set(scoped.values()) == _ids(listing.list_manage(store, viewer=TEAM))
    assert listing.count_rows(store, viewer=TEAM) == 4
    for iid in scoped.values():
        st.detail(store, iid, TEAM)


def test_a_service_viewer_loses_the_lead_domains_too():
    svc = st.Viewer(sub="svc", tenant_id=T1, manage=True, service=True,
                    lead_domains=frozenset({"hr"}))
    assert not svc.lead_domains and not svc.manage
