"""The approval card in the chat follows the SAME visibility rule as /approvals (spec
``approval-ux-wave-3`` C-3, T-C2).

Before: the relay read ``list_approvals(status="pending", tenant_id=…)`` by ``run_id`` — every
pending card of the tenant's run, whoever was reading; the transcript overlay rebuilt a card
from the live row for any viewer. Now both go through ``_approval_visibility.visible_to`` (=
``scoped_inbox`` + ``only_assigned`` on the rows, the pipeline of ``routes_approvals._visible_rows``):
a person who does not see the approval in the list gets no content of it in the chat.

Pure: ``_Store`` of ``test_chat_run_chain``, the real ``membership.visible_approvals`` (a row
with ``assigned_sub`` needs no database), the worker's approvers answered at the seam
``membership.decidable_run_ids``.

Red when reverted:
  * ``_pending_approval`` reading the tenant's pending rows again → test_relay_*
  * the overlay not gated by the list rule                        → test_overlay_*
  * the late card of a parked run not gated                       → test_parked_*
  * a streaming door not handing the principal to the read        → test_every_chat_door_*
  * the chat rule drifting from the list rule                     → test_chat_rule_is_the_list_rule
"""
from __future__ import annotations

import asyncio

import pytest

from services.api import _approval_cross_tenant, _approval_visibility as vis
from services.api import _chat_dispatch, _kb_chat_follow, _kb_chat_viewer, config_flags
from services.api import routes_approvals, routes_chat_gateway, routes_runs, routes_runs_views
from services.api.auth import Principal
from services.runtime.ai import chat_cards, chat_stream
from services.runtime.workers import membership
from services.tests.test_approval_scope import World
from services.tests.test_chat_run_chain import _approval, _run, _Store

TENANT = "fptshop"
RUN = "run_child"


def _who(name, *roles, tenant=TENANT) -> Principal:
    return Principal(username=name, email="", name="", roles=list(roles), groups=[],
                     tenant_id=tenant)


ADMIN = _who("ops", "platform.admin")
MONITOR = _who("mon", "finance.approver")
OTHER = _who("other", "finance.approver")
TEAM = _who("appr.team", "finance.approver")
LEAD = _who("lead.ams", "ams.lead", "finance.approver")
ELSEWHERE = _who("far", "finance.approver", tenant="long_chau")


def _row(approval_id="appr_1", *, assigned_sub=None, tenant=TENANT, run_id=RUN, **extra) -> dict:
    return {**_approval(run_id, approval_id), "assigned_sub": assigned_sub, "tenant_id": tenant,
            "approver_role": "finance.approver",
            "payload_json": {"manager": {"display_name": "Chị Lan", "source": "ticket"}}, **extra}


_CURRENT: dict = {}


@pytest.fixture()
def seams(monkeypatch):
    """The reads of the visibility pipeline outside the rows: the worker's approvers (a run
    named ``run_team`` has ``appr.team`` as its only approver; any other has none), the RBAC
    matrix, the cross-tenant lookups and the definition fallback of the role carve-out."""
    def decidable(target, principal, run_ids):
        return {r for r in run_ids if r != "run_team" or principal.username == "appr.team"}

    monkeypatch.setattr(membership, "decidable_run_ids", decidable)
    monkeypatch.setattr(vis, "_definition_for", lambda store, run_id: {})
    for module in (routes_runs, routes_runs_views, routes_approvals):
        monkeypatch.setattr(module, "_get_store", lambda: _CURRENT["store"])
    World(monkeypatch, {RUN: "ams", "run_team": "ams"})  # RBAC matrix, authz pairs, run → domain
    monkeypatch.setattr(_approval_cross_tenant, "_work_tenants", lambda s, sub: [])
    monkeypatch.setattr(_approval_cross_tenant, "named_approver_run_ids", lambda s, p, ids: set())
    monkeypatch.setattr(membership, "may_decide", lambda s, p, *, run_id="", worker_id=None,
                        assigned_sub=None: membership.Decision(True, "legacy_no_approvers"))
    monkeypatch.setattr(config_flags, "rbac_parameterized_enabled", lambda tenant_id=None: False)
    monkeypatch.setattr(routes_runs_views, "_workflow_owner_of_unattended_run", lambda run: "")


class _TenantStore(_Store):
    """``_Store`` with the tenant filter of ``Store.list_approvals`` (own + legacy untenanted)."""

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return [a for a in super().list_approvals(status=status, run_id=run_id)
                if tenant_id is None or a.get("tenant_id") in (tenant_id, None, "")]


def _store(*approvals) -> _Store:
    _CURRENT["store"] = _build(*approvals)  # what ``routes_approvals._get_store`` answers
    return _CURRENT["store"]


def _build(*approvals) -> _Store:
    run = _run(RUN, "awaiting_approval", parent="run_parent")
    run["inputs_json"] = {"chain": TENANT}
    team = _run("run_team", "awaiting_approval")
    team["inputs_json"] = {"chain": TENANT}
    return _TenantStore(run, team, approvals=approvals)


# ── the relay of the live turn ───────────────────────────────────────────────

def test_relay_shows_the_card_to_the_monitor_it_was_given_to_and_to_nobody_else(seams):
    store = _store(_row(assigned_sub="mon"))
    assert routes_chat_gateway._pending_approval(store, RUN, MONITOR)["approval_id"] == "appr_1"
    assert routes_chat_gateway._pending_approval(store, RUN, ADMIN)["approval_id"] == "appr_1"
    assert routes_chat_gateway._pending_approval(store, RUN, OTHER) is None
    assert routes_chat_gateway._pending_approval(store, RUN, LEAD) is None  # the list rule too


def test_relay_follows_the_workers_approvers_when_no_monitor_was_given(seams):
    store = _store(_row(run_id="run_team"), _row("appr_2"))
    assert routes_chat_gateway._pending_approval(store, "run_team", TEAM)["approval_id"] == "appr_1"
    assert routes_chat_gateway._pending_approval(store, "run_team", OTHER) is None
    assert routes_chat_gateway._pending_approval(store, RUN, OTHER)["approval_id"] == "appr_2"


def test_relay_never_reads_another_tenants_card(seams):
    store = _store(_row(tenant="long_chau"))
    assert routes_chat_gateway._pending_approval(store, RUN, OTHER) is None
    assert routes_chat_gateway._pending_approval(store, RUN, ADMIN) is not None
    assert routes_chat_gateway._pending_approval(_store(_row(tenant="")), RUN, OTHER) is not None


def test_relay_without_a_principal_is_closed(seams):
    assert routes_chat_gateway._pending_approval(_store(_row()), RUN, None) is None


def test_relay_reads_only_that_runs_pending_card(seams):
    store = _store(_row("done", status="approved"), _row("p2", run_id="run_team"))
    assert routes_chat_gateway._pending_approval(store, RUN, OTHER) is None


# ── the chat rule IS the list rule ───────────────────────────────────────────

def test_chat_rule_is_the_list_rule(seams):
    rows = [_row("a1", assigned_sub="mon"), _row("a2"), _row("a3", run_id="run_team"),
            _row("a4", tenant="long_chau"), _row("a5", status="approved", decided_by="mon"),
            _row("a6", status="rejected", decided_by="someone")]
    store = _store(*rows)
    for who in (ADMIN, MONITOR, OTHER, TEAM, LEAD, ELSEWHERE):
        home = None if who.is_admin else who.tenant_id
        mine = [r for r in rows if home is None or r["tenant_id"] in ("", home)]  # the list read
        listed = {r["approval_id"] for r in vis.scoped_inbox(
            store, who, mine, lambda pending, w=who: vis.only_assigned(store, pending, w))}
        assert {r["approval_id"] for r in vis.visible_to(store, who, rows)} == listed, who.username


# ── the transcript overlay ───────────────────────────────────────────────────

def _stored(row) -> dict:
    return chat_cards.approval_from_row(row)


def test_overlay_shows_the_card_to_who_sees_the_approval(seams):
    store = _store(_row(assigned_sub="mon"))
    (card,) = _kb_chat_viewer.viewer_cards([_stored(store.approvals[0])], MONITOR, store=store)
    assert card["approver_display"] == "Chị Lan" and card["state"] == "pending"


def test_overlay_does_not_leak_the_content_of_a_card_the_viewer_cannot_see(seams):
    store = _store(_row(assigned_sub="mon", comment="ghi chú riêng"))
    (card,) = _kb_chat_viewer.viewer_cards([_stored(store.approvals[0])], OTHER, store=store)
    assert card["can_decide"] is False and card["blocked_reason"]
    blob = str(card)
    for secret in ("Chị Lan", "ghi chú riêng", "finance.approver"):
        assert secret not in blob
    assert card["approval_id"] == "appr_1" and card["state"] == "pending"


def test_overlay_admin_and_the_workers_approver_see_theirs(seams):
    store = _store(_row(run_id="run_team"))
    for who in (ADMIN, TEAM):
        (card,) = _kb_chat_viewer.viewer_cards([_stored(store.approvals[0])], who, store=store)
        assert card["approver_display"] == "Chị Lan"
    (card,) = _kb_chat_viewer.viewer_cards([_stored(store.approvals[0])], OTHER, store=store)
    assert "Chị Lan" not in str(card)


def test_overlay_of_a_settled_card_is_unchanged(seams):
    """Out of C-3 (open question in the handoff): a settled card keeps showing its outcome."""
    store = _store(_row(status="approved", decided_by="x", comment="Đủ điều kiện"))
    (card,) = _kb_chat_viewer.viewer_cards([_stored(store.approvals[0])], OTHER, store=store)
    assert card["state"] == "approved" and card["comment"] == "Đủ điều kiện"


def _follow_message(run_status="awaiting_approval") -> dict:
    status = chat_cards.run_status(run_id=RUN, workflow_id="wf", phase=run_status)
    return {"next_step": {"run_id": RUN, "kind": "run_follow", "phase": "awaiting_approval",
                          "cards": [status]}}


def test_parked_late_card_goes_only_to_who_sees_the_approval(seams, monkeypatch):
    _store(_row(assigned_sub="mon"))

    def kinds(who):
        (msg,) = _kb_chat_viewer.with_viewer_state([_follow_message()], who)
        return [c["card"] for c in msg["next_step"]["cards"]]

    assert kinds(MONITOR) == ["run_status", "approval"]
    assert kinds(OTHER) == ["run_status"]


# ── every streaming door hands the viewer to the read ────────────────────────

class _Stop(Exception):
    pass


def _capture(monkeypatch) -> dict:
    got: dict = {}

    async def relay(**kw):
        got["read"] = kw["read_approval"]
        raise _Stop
        yield  # pragma: no cover — an async generator

    monkeypatch.setattr(chat_stream, "relay_run_status", relay)
    return got


def _drain(agen):
    async def run():
        try:
            async for _ in agen:
                pass
        except _Stop:
            pass

    asyncio.run(run())


def _prepared(store, principal) -> dict:
    return {"run_id": RUN, "workflow_id": "wf", "store": store, "tenant_id": TENANT,
            "steps_total": 1, "principal": principal, "turn_id": "t1"}


@pytest.mark.parametrize("door", ["confirm", "sheet", "chain"])
def test_every_chat_door_reads_the_card_as_the_viewer(seams, monkeypatch, door):
    store = _store(_row(assigned_sub="mon"))
    got = _capture(monkeypatch)
    for who, shown in ((MONITOR, True), (OTHER, False)):
        got.clear()
        if door == "confirm":
            monkeypatch.setattr(routes_chat_gateway, "tool_reply_now", lambda prepared: "")
            _drain(routes_chat_gateway._confirm_stream(_prepared(store, who)))
        elif door == "sheet":
            _drain(_chat_dispatch.sheet_run_stream(_prepared(store, who)))
        else:
            _drain(_kb_chat_follow._relay_chain(_prepared(store, who), tenant_id=TENANT,
                                                principal=who))
        assert (got["read"]() is not None) is shown, (door, who.username)
