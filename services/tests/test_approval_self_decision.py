"""#2364 — separation-of-duties exception BY POLICY: the run's initiator may decide the
approvals of a step the admin switched ``initiator_may_decide`` on (ADR-0109).

Root (reproduced 2026-11-20, FADS-52365, run_d846a08d54a44e20): a chat run's initiator is the
asker; ``routes_approvals._assert_not_initiator`` (TD-0465) refused them on the s06 card, so
nobody could press it in chat. The flow's owner decides, per tenant x flow x step, in the ONE
policy table (``approval_step_policies.initiator_may_decide``, off by default), that the person
who started the run may decide it; the step's role still applies; every such decision is audited
``approval.self_decided``, every setting ``admin.approval_self_decision.set``.

Red when reverted (each on its own):
  * the ``approval_self_decision`` branch of ``routes_approvals._assert_not_initiator`` →
    ``test_policy_on_the_initiator_approves_and_rejects_and_it_is_audited``,
    ``test_decide_refusal_and_the_chat_card_follow_the_policy``;
  * that branch made unconditional → ``test_policy_off_keeps_separation_of_duties``;
  * role gate order (role before SoD) → ``test_the_initiator_still_needs_the_steps_role``;
  * the fingerprint check in ``initiator_may_decide`` → ``test_a_step_changed_since_the_setting_is_refused``;
  * ``_audit_self_decision`` → the audit assertions;
  * ``set_policies`` carry-over → ``test_set_policies_keeps_the_flag_unless_told``;
  * the admin route's audit / flag → ``test_admin_put_sets_the_flag_and_audits_once``;
  * ``approval_auto_rules._initiator_may_decide`` → ``test_an_auto_rule_person_may_be_the_initiator_under_the_policy``;
  * ``_notification_approvals`` → ``test_the_feed_shows_the_initiator_their_own_card_under_the_policy``.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import Principal, make_dev_token
from services.runtime import approval_auto_rules as rules
from services.runtime import approval_step_policy as policy

from .test_approval_step_catalog import FLOW, STEP_OK, flow_definition, seed_flows

ASKER = "finance.approver"  # SEED user: role finance.approver, chain fptshop
TENANT = "fptshop"


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    from services.api import routes_runs

    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    monkeypatch.setattr(rules, "account_refusal", lambda person: None)
    seed_flows(pg_store)
    return pg_store


def _policy(store, *, tenant=TENANT, flag=True, definition=None, step=STEP_OK) -> None:
    definition = definition or flow_definition()
    with store._conn() as conn:
        policy.set_policies(
            conn, tenants=[tenant], flow_key=FLOW, step_id=step, mode="require", fallback=None,
            fingerprints={tenant: policy.step_fingerprint(definition, step)},
            uses_own_pat=False, by="admin.platform", initiator_may_decide=flag)


def _card(store, initiator=ASKER, tenant=TENANT, role="finance.approver"):
    run_id = store.create_run(f"{FLOW}.{tenant}", "1", {"chain": tenant}, workspace="/tmp/ws",
                              initiator=initiator)
    return run_id, store.create_approval(run_id, STEP_OK, role, {})


def _audit(store, run_id, event):
    return [r for r in store.list_audit_for_run(run_id) if r["event_type"] == event]


def _principal(username, roles):
    return Principal(username=username, email="", name="", roles=list(roles), groups=[],
                     tenant_id=TENANT)


def test_policy_on_the_initiator_approves_and_rejects_and_it_is_audited(client, store):
    _policy(store)
    for status in ("approved", "rejected"):
        run_id, appr = _card(store)
        r = client.post(f"/approvals/{appr}/decide", json={"status": status},
                        headers=_bearer(ASKER))
        assert r.status_code != 403, r.text  # downstream Temporal signal may fail in-process
        assert store.get_approval(appr)["status"] == status
        [line] = _audit(store, run_id, policy.EVENT_SELF_DECIDED)
        assert line["payload_json"]["status"] == status and line["actor"] == ASKER


def test_policy_off_keeps_separation_of_duties(client, store):
    for setup in (lambda: None, lambda: _policy(store, flag=False)):  # no row / flag false
        setup()
        run_id, appr = _card(store)
        r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                        headers=_bearer(ASKER))
        assert r.status_code == 403 and r.json().get("reason") == "self_approval_forbidden", r.text
        assert store.get_approval(appr)["status"] == "pending"
        assert not _audit(store, run_id, policy.EVENT_SELF_DECIDED)


def test_the_policy_is_per_tenant_and_per_step(client, store):
    _policy(store, tenant="long_chau")  # another tenant's flag never lifts SoD here
    run_id, appr = _card(store)
    assert client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                       headers=_bearer(ASKER)).status_code == 403
    _policy(store)
    run_id, other = _card(store)
    other_step = store.create_approval(run_id, "s09_other", "finance.approver", {})
    assert client.post(f"/approvals/{other_step}/decide", json={"status": "approved"},
                       headers=_bearer(ASKER)).status_code == 403  # a step the flag is not on


def test_the_initiator_still_needs_the_steps_role(store):
    from services.api.errors import AppException
    from services.api.routes_approvals import _decidable

    _policy(store)
    _, appr = _card(store, initiator="no.role")
    with pytest.raises(AppException, match="PERMISSION_DENIED"):
        _decidable(store, appr, _principal("no.role", ["finance.operator"]))
    _decidable(store, appr, _principal("no.role", ["finance.approver"]))  # holds it: passes


def test_admin_as_initiator_still_needs_the_steps_role(store):
    from services.api.errors import AppException
    from services.api.routes_approvals import _decidable

    _policy(store)
    _, appr = _card(store, initiator="admin.platform")
    admin = _principal("admin.platform", ["platform.admin"])
    with pytest.raises(AppException, match="PERMISSION_DENIED"):
        _decidable(store, appr, admin)  # no step role ⇒ no exemption for the exception
    _decidable(store, appr, _principal("admin.platform", ["platform.admin", "finance.approver"]))
    # any other person keeps the old behaviour: an admin who did not start the run passes
    _, other = _card(store, initiator="finance.lead")
    _decidable(store, other, admin)


def test_a_step_changed_since_the_setting_is_refused(store):
    from services.api.errors import AppException
    from services.api.routes_approvals import _decidable

    _policy(store, definition=flow_definition(title="Tiêu đề cũ"))  # saved on another step body
    _, appr = _card(store)
    with pytest.raises(AppException, match="APPROVAL_SELF_DECISION"):
        _decidable(store, appr, _principal(ASKER, ["finance.approver"]))


def test_decide_refusal_and_the_chat_card_follow_the_policy(store):
    from services.api._kb_chat_viewer import _approval_card
    from services.api.routes_approvals import decide_refusal
    from services.runtime.ai.chat_cards import approval_from_row

    asker = _principal(ASKER, ["finance.approver"])
    _, off = _card(store)
    assert "không thể tự duyệt" in (decide_refusal(store, off, asker) or "")
    _policy(store)
    _, on = _card(store)
    assert decide_refusal(store, on, asker) is None
    card = _approval_card(approval_from_row(store.get_approval(on)), asker, store)
    assert card["can_decide"] is True


def test_another_person_deciding_is_not_a_self_decision(client, store):
    _policy(store)
    run_id, appr = _card(store, initiator="finance.lead")
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer(ASKER))
    assert r.status_code != 403, r.text
    assert not _audit(store, run_id, policy.EVENT_SELF_DECIDED)


def test_set_policies_keeps_the_flag_unless_told(store):
    _policy(store, flag=True)
    definition = flow_definition()
    fp = {TENANT: policy.step_fingerprint(definition, STEP_OK)}

    def put(**kw):
        with store._conn() as conn:
            return policy.set_policies(conn, tenants=[TENANT], flow_key=FLOW, step_id=STEP_OK,
                                       mode="auto", fallback=None, fingerprints=fp,
                                       uses_own_pat=False, by="admin.platform", **kw)[0]

    row = put()  # a mode change alone never switches the exception off
    assert row["initiator_may_decide"] is True and row["previous_initiator_may_decide"] is True
    assert put(initiator_may_decide=False)["initiator_may_decide"] is False
    assert put()["initiator_may_decide"] is False


def test_admin_put_sets_the_flag_and_audits_once(client, store):
    def put(body):
        return client.put(f"/admin/auto-approval/steps/{FLOW}/{STEP_OK}",
                          json={"tenants": [TENANT], **body}, headers=_bearer("admin.platform"))

    def sets():
        with store._conn() as c:
            return c.execute("SELECT actor, payload_json FROM audit_events WHERE event_type = "
                             "'admin.approval_self_decision.set'").fetchall()

    r = put({"mode": "require", "initiator_may_decide": True})
    assert r.status_code == 200, r.text
    assert r.json()["tenants"][0]["policy"]["initiator_may_decide"] is True
    [line] = sets()
    assert line["actor"] == "admin.platform"
    assert put({"mode": "require", "initiator_may_decide": True}).status_code == 200
    assert put({"mode": "inherit_parent", "fallback": "require"}).status_code == 200  # keeps it
    assert len(sets()) == 1
    assert put({"mode": "require", "initiator_may_decide": False}).status_code == 200
    assert len(sets()) == 2
    # a step the admin cannot switch (not an approval) is refused with nothing saved
    r = client.put(f"/admin/auto-approval/steps/{FLOW}/s04_write",
                   json={"tenants": [TENANT], "mode": "require", "initiator_may_decide": True},
                   headers=_bearer("admin.platform"))
    assert r.status_code == 422


def test_an_auto_rule_person_may_be_the_initiator_under_the_policy(store):
    definition = flow_definition()
    run = {"run_id": "r", "worker_id": "", "initiator": "someone"}
    kw = dict(person="someone", departments=(), tenant_id="long_chau",
              workflow_id=f"{FLOW}.long_chau", step_id=STEP_OK, run=run, definition=definition)
    with store._conn() as conn:
        assert rules._person_refusal(store, conn, **kw) == rules.INITIATOR
    _policy(store, tenant="long_chau")
    with store._conn() as conn:
        assert rules._person_refusal(store, conn, **kw) != rules.INITIATOR


def test_the_feed_shows_the_initiator_their_own_card_under_the_policy(store):
    from datetime import datetime, timezone

    from services.api._notification_approvals import decidable_pending

    def feed():
        rows, _ = decidable_pending(store, _principal(ASKER, ["finance.approver"]),
                                    tenant=TENANT, cutoff=datetime(2000, 1, 1, tzinfo=timezone.utc))
        return {r["approval_id"] for r in rows}

    _, appr = _card(store)
    assert appr not in feed()
    _policy(store)
    assert appr in feed()


def test_the_shared_audit_writes_only_when_the_decider_is_the_initiator(store):
    """The manual decide route and the auto-rule branch of the activity share this one audit."""
    run_id, appr = _card(store)
    row = store.get_approval(appr)
    policy.audit_self_decided(store, row, "finance.lead", "approved")  # someone else: nothing
    assert not _audit(store, run_id, policy.EVENT_SELF_DECIDED)
    policy.audit_self_decided(store, row, ASKER, "approved")
    [line] = _audit(store, run_id, policy.EVENT_SELF_DECIDED)
    assert line["actor"] == ASKER and line["payload_json"]["approval_id"] == appr
