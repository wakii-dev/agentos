"""Who sees what on /approvals — the viewer × tab matrix (spec ``approval-ux-wave-3`` P-C,
C-1 / C-2, T-C1), pinned BEFORE the failed-run rule changes.

Pure: the seams of ``_approval_scope`` (``World``: RBAC matrix, ``_pairs``, run → domain) and
of ``membership`` (the worker's approvers), no database.

Tabs: Chờ duyệt (pending) · Đã duyệt / Đã từ chối / Tất cả (decided part) · Cần xử lý
(``auto_run_failures``). Viewers: admin, lead, auditor, the ticket's Monitor, another person
who is only a Monitor elsewhere, a member of the row's domain, a member of another domain, a
person with no domain, a service principal.

What C-2 CHANGES (and nothing else): a failed-run row WITHOUT ``monitor_email`` is also seen
by every member of its domain (any rank, no ``approvals.view_domain`` needed). Those cases
are ``test_failed_run_without_monitor_*``; every other case here is green on the code BEFORE
the change and must stay green after it.

Red when reverted:
  * the domain-member branch removed                     → test_failed_run_without_monitor_*
  * the branch opened to a row that HAS a Monitor        → test_failed_run_with_monitor_*
  * the branch reading the permission instead of pairs   → test_failed_run_without_monitor_*
  * ``can_act`` following the widened visibility         → test_can_act_is_not_widened
  * an empty / blank domain matching nobody-or-everybody → test_failed_run_without_domain_*
  * a service principal opened                           → test_a_service_principal_*
"""
from __future__ import annotations

import pytest

from services.api import _approval_scope as sc
from services.api import _approval_visibility as vis
from services.api.auth import Principal
from services.runtime.workers import membership
from services.tests.test_approval_scope import World, _failure, _p

ADMIN = _p("ops", "platform.admin")
LEAD = _p("lead.ams", "ams.lead")
AUDITOR = _p("audit.ams", "ams.auditor")
MONITOR = _p("mon", "hr.approver", email="m@frt.vn")          # the ticket's Monitor, domain hr
OTHER_MONITOR = _p("mon2", "hr.approver", email="o@frt.vn")   # a Monitor of another ticket
AMS_OPERATOR = _p("op.ams", "ams.operator", email="op@frt.vn")  # belongs to ams, no view_domain
AMS_APPROVER = _p("appr.ams", "ams.approver", email="ap@frt.vn")
FIN_PERSON = _p("fin", "finance.approver", email="f@frt.vn")  # another domain
HR_PERSON = _p("hr1", "hr.approver", email="h@frt.vn")        # another domain
NO_DOMAIN = _p("nodom", "ams.staff", email="n@frt.vn")        # a role with no domain pair
SERVICE = _p("svc", "ams.lead", kind="service", email="m@frt.vn")

WITH_MONITOR = _failure(domain="ams", monitor_email="m@frt.vn")
NO_MONITOR = _failure(domain="ams", monitor_email=None)
BLANK_MONITOR = _failure(domain="ams", monitor_email="")
NO_DOMAIN_ROW = _failure(domain="", monitor_email=None)
NO_DOMAIN_MONITOR = _failure(domain="", monitor_email="m@frt.vn")
FIN_NO_MONITOR = _failure(domain="finance", monitor_email=None)
UPPER_DOMAIN = _failure(domain=" AMS ", monitor_email=None)


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch, {"r_ams": "ams", "r_fin": "finance", "r_none": ""})


# ── Cần xử lý: what stays as it is (green before and after) ─────────────────

STAYS = [
    # admin: everything, whatever the row says (C-1)
    (ADMIN, WITH_MONITOR, True), (ADMIN, NO_MONITOR, True), (ADMIN, NO_DOMAIN_ROW, True),
    (ADMIN, FIN_NO_MONITOR, True),
    # lead / auditor of the domain: their domain, with or without a Monitor (C-1)
    (LEAD, WITH_MONITOR, True), (LEAD, NO_MONITOR, True), (LEAD, BLANK_MONITOR, True),
    (LEAD, FIN_NO_MONITOR, False), (LEAD, NO_DOMAIN_ROW, False),
    (AUDITOR, WITH_MONITOR, True), (AUDITOR, NO_MONITOR, True),
    (AUDITOR, FIN_NO_MONITOR, False), (AUDITOR, NO_DOMAIN_ROW, False),
    # the ticket's Monitor sees the row they monitor, and only that one (C-2)
    (MONITOR, WITH_MONITOR, True), (MONITOR, NO_DOMAIN_MONITOR, True),
    (OTHER_MONITOR, WITH_MONITOR, False), (OTHER_MONITOR, NO_DOMAIN_MONITOR, False),
    # a row WITH a Monitor is seen by nobody else of its domain (C-2)
    (AMS_OPERATOR, WITH_MONITOR, False), (AMS_APPROVER, WITH_MONITOR, False),
    (FIN_PERSON, WITH_MONITOR, False), (HR_PERSON, WITH_MONITOR, False),
    (NO_DOMAIN, WITH_MONITOR, False),
    # another domain's row, a row with no domain, a person with no domain
    (AMS_OPERATOR, FIN_NO_MONITOR, False), (AMS_OPERATOR, NO_DOMAIN_ROW, False),
    (AMS_OPERATOR, NO_DOMAIN_MONITOR, False),
    (NO_DOMAIN, NO_MONITOR, False), (NO_DOMAIN, NO_DOMAIN_ROW, False),
    (HR_PERSON, NO_MONITOR, False), (HR_PERSON, FIN_NO_MONITOR, False),
    (MONITOR, NO_MONITOR, False),  # a Monitor of another ticket, domain hr ≠ ams
    # a service principal is scoped by worker binding, never by domain or e-mail
    (SERVICE, WITH_MONITOR, False), (SERVICE, NO_MONITOR, False), (SERVICE, NO_DOMAIN_ROW, False),
]


@pytest.mark.parametrize("viewer,row,expected", STAYS, ids=lambda v: getattr(v, "username", None)
                         if isinstance(v, Principal) else None)
def test_failed_run_rules_that_do_not_change(world, viewer, row, expected):
    assert sc.failed_run_visible(viewer, row) is expected


# ── Cần xử lý: what C-2 opens ───────────────────────────────────────────────

def test_failed_run_without_monitor_is_seen_by_every_member_of_its_domain(world):
    for row in (NO_MONITOR, BLANK_MONITOR, UPPER_DOMAIN):
        assert sc.failed_run_visible(AMS_OPERATOR, row) is True
        assert sc.failed_run_visible(AMS_APPROVER, row) is True
    assert sc.failed_run_visible(FIN_PERSON, FIN_NO_MONITOR) is True
    # no ``approvals.view_domain`` needed: neither of them holds it
    assert sc.view_domains(AMS_OPERATOR) == frozenset()


def test_failed_run_without_monitor_stays_hidden_from_other_domains(world):
    assert sc.failed_run_visible(HR_PERSON, NO_MONITOR) is False
    assert sc.failed_run_visible(FIN_PERSON, NO_MONITOR) is False
    assert sc.failed_run_visible(AMS_OPERATOR, FIN_NO_MONITOR) is False


def test_failed_run_with_monitor_is_not_opened_to_the_domain(world):
    assert sc.failed_run_visible(AMS_OPERATOR, WITH_MONITOR) is False
    assert sc.failed_run_visible(AMS_APPROVER, WITH_MONITOR) is False


def test_failed_run_without_domain_is_not_opened_to_anyone_new(world):
    for viewer in (AMS_OPERATOR, NO_DOMAIN, FIN_PERSON, HR_PERSON):
        assert sc.failed_run_visible(viewer, NO_DOMAIN_ROW) is False
    assert sc.failed_run_visible(AMS_OPERATOR, _failure(domain=None, monitor_email=None)) is False


def test_a_service_principal_is_not_opened_by_its_domain(world):
    assert sc.failed_run_visible(SERVICE, NO_MONITOR) is False
    assert sc.member_domains(SERVICE) == frozenset()


def test_member_domains_are_the_domains_of_the_pairs_at_any_rank(world):
    assert sc.member_domains(AMS_OPERATOR) == frozenset({"ams"})
    assert sc.member_domains(LEAD) == frozenset({"ams"})
    assert sc.member_domains(NO_DOMAIN) == frozenset()


def test_the_batch_reuses_the_member_domains(world, monkeypatch):
    members = sc.member_domains(AMS_OPERATOR)
    monkeypatch.setattr(sc, "_pairs", lambda p: (_ for _ in ()).throw(AssertionError("per row")))
    assert all(sc.failed_run_visible(AMS_OPERATOR, NO_MONITOR, domains=frozenset(),
                                     members=members) for _ in range(5))


# ── Cần xử lý: acting is NOT widened (C-2) ──────────────────────────────────

def test_can_act_is_not_widened(world):
    """A member of the domain now SEES a row with no Monitor, yet what they may DO is what it
    was: they did not see the row before, so ``can_act`` stays False — also for the one who
    holds ``approvals.failed_runs.act`` (operator / approver of ams)."""
    assert sc.failed_run_visible(AMS_OPERATOR, NO_MONITOR) is True
    assert sc.can_act(AMS_OPERATOR, NO_MONITOR) is False
    assert sc.can_act(AMS_APPROVER, NO_MONITOR) is False
    assert sc.can_act(AMS_OPERATOR, UPPER_DOMAIN) is False
    # the people who could act before still can
    assert sc.can_act(ADMIN, NO_MONITOR) is True
    assert sc.can_act(LEAD, NO_MONITOR) is True
    assert sc.can_act(AUDITOR, NO_MONITOR) is False     # sees, no act permission
    monitor_op = _p("mo", "ams.operator", email="m@frt.vn")
    assert sc.can_act(monitor_op, WITH_MONITOR) is True  # the Monitor who also holds act
    assert sc.can_act(MONITOR, WITH_MONITOR) is False    # a Monitor without the permission


def test_can_act_ignores_the_batch_members(world):
    assert sc.can_act(AMS_OPERATOR, NO_MONITOR, domains=frozenset(),
                      members=frozenset({"ams"})) is False


# ── Chờ duyệt / Đã quyết định (unchanged; the list rule, pinned) ────────────

def _row(approval_id, status, run_id, *, decided_by=None, assigned_sub=None) -> dict:
    return {"approval_id": approval_id, "status": status, "run_id": run_id,
            "decided_by": decided_by, "assigned_sub": assigned_sub}


ROWS = [
    _row("p_open", "pending", "r_open"),                          # no Monitor, worker w/o approvers
    _row("p_team", "pending", "r_team"),                          # no Monitor, worker's approvers
    _row("p_mon", "pending", "r_ams", assigned_sub="mon"),        # given to a Monitor
    _row("d_mine", "approved", "r_fin", decided_by="fin"),
    _row("d_other", "rejected", "r_fin", decided_by="someone"),
    _row("d_ams", "approved", "r_ams", decided_by="someone"),
    _row("d_none", "cancelled", "r_none", decided_by="system:run_ended"),
]


@pytest.fixture
def inbox(world, monkeypatch):
    """O-4 at the seam: ``r_open`` = a worker with no approvers (everyone), ``r_team`` = a
    worker whose approvers are ``appr.ams`` only. (``_assignee_verdict`` is the real one.)"""
    def decidable(target, principal, run_ids):
        names = {str(principal.username)}
        return {r for r in run_ids if r == "r_open" or (r == "r_team" and "appr.ams" in names)}

    monkeypatch.setattr(membership, "decidable_run_ids", decidable)
    monkeypatch.setattr(vis, "readmit_by_role", lambda store, p, rows, visible: list(visible))
    return object()


def _seen(inbox, viewer) -> list[str]:
    out = vis.scoped_inbox(inbox, viewer, ROWS,
                           lambda pending: vis.only_assigned(inbox, pending, viewer))
    return [r["approval_id"] for r in out]


@pytest.mark.parametrize("viewer,expected", [
    # admin: everything
    (ADMIN, ["p_open", "p_team", "p_mon", "d_mine", "d_other", "d_ams", "d_none"]),
    # lead / auditor of ams: the pending rule of a person + the decided rows of their domain
    (LEAD, ["p_open", "d_ams"]),
    (AUDITOR, ["p_open", "d_ams"]),
    # the Monitor the ticket was given to: theirs + the open one
    (MONITOR, ["p_open", "p_mon"]),
    # the worker's approver, and a person of the same domain without any assignment
    (_p("appr.ams", "ams.approver"), ["p_open", "p_team"]),
    (AMS_OPERATOR, ["p_open"]),
    # the person who decided one: only that decided row
    (FIN_PERSON, ["p_open", "d_mine"]),
    (HR_PERSON, ["p_open"]),
    (NO_DOMAIN, ["p_open"]),
], ids=lambda v: getattr(v, "username", None) if isinstance(v, Principal) else None)
def test_the_inbox_by_viewer(inbox, viewer, expected):
    assert sorted(_seen(inbox, viewer)) == sorted(expected)


def test_a_pending_row_given_to_a_monitor_is_theirs_alone(inbox):
    for viewer in (LEAD, AUDITOR, AMS_OPERATOR, HR_PERSON, OTHER_MONITOR):
        assert "p_mon" not in _seen(inbox, viewer)
    assert "p_mon" in _seen(inbox, MONITOR) and "p_mon" in _seen(inbox, ADMIN)


def test_decided_rows_of_somebody_else_are_never_shown_to_a_plain_person(inbox):
    for viewer in (AMS_OPERATOR, HR_PERSON, NO_DOMAIN, MONITOR):
        assert not {"d_other", "d_ams", "d_none"} & set(_seen(inbox, viewer))


# ── Chờ duyệt: the visible_to_roles carve-out (C-2, B 2026-12-16) ──────────────
# The bug B saw: khaidd3 (an AMS member) read duytt37's W1-02 card because every W1-02
# approval step lists ``visible_to_roles: [ams.lead, ams.operator, ams.approver,
# ams.auditor]``. For a plain person: no Monitor ⇒ the team sees it; a Monitor ⇒ only them.
# Lead / auditor keep what they had.

W1_ROLES = ["ams.lead", "ams.operator", "ams.approver", "ams.auditor"]


@pytest.fixture
def carve_out(world, monkeypatch):
    monkeypatch.setattr(vis, "_definition_for", lambda store, run_id: {
        "steps": [{"id": "s05_approval", "type": "approval", "visible_to_roles": W1_ROLES}]})
    return object()


def _card(assigned_sub=None, run_id="r_ams") -> dict:
    return {"approval_id": "a1", "status": "pending", "run_id": run_id,
            "step_id": "s05_approval", "assigned_sub": assigned_sub}


def _readmitted(store, viewer, row) -> bool:
    return bool(vis.readmit_by_role(store, viewer, [row], []))


def test_a_card_handed_to_a_monitor_is_not_shown_to_the_rest_of_the_team(carve_out):
    card = _card(assigned_sub="duytt37")
    for viewer in (AMS_OPERATOR, AMS_APPROVER):
        assert _readmitted(carve_out, viewer, card) is False


def test_a_card_handed_to_a_monitor_is_still_shown_to_lead_and_auditor(carve_out):
    card = _card(assigned_sub="duytt37")
    for viewer in (LEAD, AUDITOR):
        seen = vis.readmit_by_role(carve_out, viewer, [card], [])
        assert len(seen) == 1 and seen[0]["can_decide"] is False


def test_a_card_with_no_monitor_is_still_shown_to_the_team_read_only(carve_out):
    card = _card(assigned_sub=None)
    for viewer in (AMS_OPERATOR, AMS_APPROVER, LEAD, AUDITOR):
        assert _readmitted(carve_out, viewer, card) is True


def test_a_monitor_card_opens_to_a_lead_only_through_a_lead_role_the_step_lists(world,
                                                                               monkeypatch):
    """A step listing only operator roles opens a Monitor's card to nobody new — even a lead
    whose lead role the step does not list."""
    monkeypatch.setattr(vis, "_definition_for", lambda store, run_id: {
        "steps": [{"id": "s05_approval", "type": "approval",
                   "visible_to_roles": ["ams.operator", "ams.approver"]}]})
    card = _card(assigned_sub="duytt37")
    for viewer in (LEAD, AUDITOR, AMS_OPERATOR, AMS_APPROVER):
        assert _readmitted(object(), viewer, card) is False
