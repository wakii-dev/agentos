"""approvals-rejected-block-failed-runs T-4 — the scan block on the approvals API (R-2, D-4).

PG-only (run via ``scripts/test-eks.sh``). The ticket run + its rejected approval are made by the
REAL poll and ``Store.decide_approval`` (as in ``test_ticket_scan_block``); the routes are driven
with dev tokens. Covers ``GET /approvals`` (``scan_block`` on a rejected approval, who may release)
and ``POST /approvals/{id}/scan-block/release`` (who may, what it writes, what it never does).

Red when reverted (each gate on its own):
  * ``with_scan_blocks`` dropped from ``list_approvals``            → test_scan_block_*
  * ``can_release`` replaced by "can see"                           → test_can_release_by_viewer
  * the release route not checking ``can_release``                  → test_auditor_cannot_release
  * the release route not checking the caller sees the approval     → test_a_caller_who_cannot_see_*
  * release minting / dispatching a run                             → test_release_opens_the_block_only
  * a second release writing a second audit                         → test_a_second_release_is_a_no_op
  * the tenant gate listing the run's approvals again (review P3-3) → test_the_tenant_check_*
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import SEED_USERS, make_dev_token
from services.tests.test_dwf_trigger_ticket_poll import TENANT, WF, _runs, store  # noqa: F401
from services.tests.test_ticket_scan_block import _audits, _blocks, _reject, _start

USERS = {  # name → (roles, tenant)
    "sb.lead": (["ams.lead"], TENANT),
    "sb.auditor": (["ams.auditor"], TENANT),
    "sb.rejecter": (["ams.approver"], TENANT),   # decided the approval: sees + releases it
    "sb.stranger": (["finance.approver"], TENANT),
    "sb.admin": (["platform.admin"], TENANT),
    "sb.lead.other": (["ams.lead"], "long_chau"),
}


@pytest.fixture
def client(monkeypatch, store) -> TestClient:  # noqa: F811 - the poll suite's PG store
    monkeypatch.setattr(app_module, "_store", store)
    for name, (roles, tenant) in USERS.items():
        monkeypatch.setitem(SEED_USERS, name, {
            "password": "demo", "email": f"{name}@example.test", "name": name,
            "roles": list(roles), "groups": list(roles), "chain": tenant})
    return TestClient(app, raise_server_exceptions=False)


def _h(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _rejected_ticket(store, monkeypatch, tmp_path) -> tuple[str, str]:
    """The poll's run of AMS-101 in domain ``ams`` whose approval ``sb.rejecter`` rejected
    → (run id, approval id). The ticket is now blocked."""
    _, run_id = _start(store, monkeypatch, tmp_path)
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET domain = 'ams' WHERE id = %s", (WF,))
    return run_id, _reject(store, run_id, by="sb.rejecter", comment="không đúng")


def _listed(client, user: str, status: str = "rejected") -> dict[str, dict]:
    r = client.get("/approvals", params={"status": status}, headers=_h(user))
    assert r.status_code == 200, r.text
    return {a["approval_id"]: a for a in r.json()}


def _release(client, approval_id: str, user: str, body=None):
    return client.post(f"/approvals/{approval_id}/scan-block/release", json=body,
                       headers=_h(user))


# ── GET /approvals: scan_block ───────────────────────────────────────────────

def test_scan_block_is_on_a_rejected_approval_of_a_blocked_ticket(client, store, monkeypatch,
                                                                   tmp_path):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    block = _listed(client, "sb.admin")[appr]["scan_block"]
    assert set(block) == {"status", "item_key", "blocked_at", "can_release"}
    assert (block["status"], block["item_key"], block["can_release"]) == ("active", "AMS-101", True)
    assert block["blocked_at"]


@pytest.mark.parametrize("user,sees,can", [
    ("sb.admin", True, True),
    ("sb.lead", True, True),            # lead of the run's domain
    ("sb.rejecter", True, True),        # the person who rejected it
    ("sb.auditor", True, False),        # reads the domain, never lifts a block
    ("sb.stranger", False, False),
    ("sb.lead.other", False, False),
])
def test_can_release_by_viewer(client, store, monkeypatch, tmp_path, user, sees, can):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    listed = _listed(client, user)
    if not sees:
        assert appr not in listed
        return
    assert listed[appr]["scan_block"]["can_release"] is can


def test_no_scan_block_key_when_there_is_nothing_to_show(client, store, monkeypatch, tmp_path):
    run_id, rejected = _rejected_ticket(store, monkeypatch, tmp_path)
    approved = store.create_approval(run_id, "other", "ams.approver", {})
    store.decide_approval(approved, "approved", decided_by="sb.rejecter")
    manual = store.create_run(WF, "1", {"chain": TENANT}, workspace=str(tmp_path),
                              initiator="finance.lead")
    manual_rejected = _reject(store, manual, by="sb.rejecter")  # no ticket started this run
    both = {**_listed(client, "sb.admin", "approved"), **_listed(client, "sb.admin")}
    assert "scan_block" in both[rejected]
    assert "scan_block" not in both[approved]
    assert "scan_block" not in both[manual_rejected]
    assert len(_blocks(store)) == 1


def test_scan_block_follows_the_release(client, store, monkeypatch, tmp_path):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    assert _release(client, appr, "sb.lead", {"note": "đã xác minh"}).status_code == 200
    block = _listed(client, "sb.lead")[appr]["scan_block"]
    assert (block["status"], block["released_by"], block["can_release"]) == (
        "released", "sb.lead", False)
    assert block["released_at"]


# ── POST /approvals/{id}/scan-block/release ──────────────────────────────────

def test_release_opens_the_block_only(client, store, monkeypatch, tmp_path):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    runs_before = _runs(store)
    r = _release(client, appr, "sb.lead", {"note": "  đã xác minh  "})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"status", "released_by", "released_at"}
    assert (body["status"], body["released_by"]) == ("released", "sb.lead") and body["released_at"]
    [block] = _blocks(store)
    assert (block["status"], block["released_by"], block["release_note"]) == (
        "released", "sb.lead", "đã xác minh")
    from services.runtime.triggers.ticket_scan_block import blocked_keys
    assert blocked_keys(store, TENANT, ["AMS-101"]) == set()
    assert _runs(store) == runs_before  # OQ-5: it never starts a run
    [audit] = _audits(store, "trigger.ticket.unblocked")
    assert audit["actor"] == "sb.lead" and audit["payload_json"]["item_key"] == "AMS-101"


def test_a_second_release_is_a_no_op(client, store, monkeypatch, tmp_path):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    first = _release(client, appr, "sb.lead").json()
    again = _release(client, appr, "sb.admin", {"note": "lại"})
    assert again.status_code == 200, again.text
    assert again.json() == first                       # the original release, not rewritten
    assert len(_audits(store, "trigger.ticket.unblocked")) == 1
    assert _blocks(store)[0]["release_note"] is None


@pytest.mark.parametrize("user", ["sb.admin", "sb.lead", "sb.rejecter"])
def test_who_may_release(client, store, monkeypatch, tmp_path, user):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    assert _release(client, appr, user).status_code == 200


def test_auditor_cannot_release(client, store, monkeypatch, tmp_path):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    r = _release(client, appr, "sb.auditor")
    assert r.status_code == 403, r.text
    assert _blocks(store)[0]["status"] == "active"
    assert _audits(store, "trigger.ticket.unblocked") == []


@pytest.mark.parametrize("user", ["sb.stranger", "sb.lead.other"])
def test_a_caller_who_cannot_see_the_approval_gets_404(client, store, monkeypatch, tmp_path, user):
    """A same-tenant person outside the domain who is not the decider sees nothing; another
    tenant's caller is filtered by the tenant rule of ``GET /approvals``. Both 404, no hint."""
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    r = _release(client, appr, user)
    assert r.status_code == 404, r.text
    assert _blocks(store)[0]["status"] == "active"


def test_a_lead_of_another_tenant_gets_404_even_with_the_domain_and_role(client, store,
                                                                         monkeypatch, tmp_path):
    """``sb.lead.other`` holds ``ams.lead`` like ``sb.lead`` (who may release), but in
    ``long_chau``: the approval is of ``fptshop`` ⇒ 404, nothing opened, no audit."""
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    r = _release(client, appr, "sb.lead.other", {"note": "x"})
    assert r.status_code == 404, r.text
    assert _audits(store, "trigger.ticket.unblocked") == []
    assert (_blocks(store)[0]["status"], _blocks(store)[0]["release_note"]) == ("active", None)
    assert _release(client, appr, "sb.lead").status_code == 200  # same role, own tenant: allowed


def test_the_tenant_check_reads_only_this_approval(client, store, monkeypatch, tmp_path):
    """Review P3-3: the tenant gate is ONE direct, tenant-filtered read of this approval — never
    the whole approval list of its run."""
    run_id, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    for i in range(3):
        store.create_approval(run_id, f"extra_{i}", "ams.approver", {})

    def no_list(*a, **k):
        raise AssertionError("release must not list the run's approvals")

    monkeypatch.setattr(store, "list_approvals", no_list)
    assert _release(client, appr, "sb.lead.other").status_code == 404   # still tenant-bound
    assert _release(client, appr, "sb.lead").status_code == 200


def test_release_answers_404_for_what_is_not_there(client, store, monkeypatch, tmp_path):
    run_id, _ = _rejected_ticket(store, monkeypatch, tmp_path)
    assert _release(client, "appr_does_not_exist", "sb.admin").status_code == 404
    manual = store.create_run(WF, "1", {"chain": TENANT}, workspace=str(tmp_path),
                              initiator="finance.lead")
    no_ticket = _reject(store, manual, by="sb.rejecter")
    assert _release(client, no_ticket, "sb.admin").status_code == 404  # no ticket, no block


def test_only_a_rejected_approval_has_a_block_to_release(client, store, monkeypatch, tmp_path):
    run_id, _ = _rejected_ticket(store, monkeypatch, tmp_path)
    approved = store.create_approval(run_id, "other", "ams.approver", {})
    store.decide_approval(approved, "approved", decided_by="sb.rejecter")
    r = _release(client, approved, "sb.admin")
    assert r.status_code == 409, r.text
    assert _blocks(store)[0]["status"] == "active"


def test_release_note_is_bounded(client, store, monkeypatch, tmp_path):
    _, appr = _rejected_ticket(store, monkeypatch, tmp_path)
    assert _release(client, appr, "sb.lead", {"note": "x" * 501}).status_code == 422
    assert _blocks(store)[0]["status"] == "active"
    assert _release(client, appr, "sb.lead", {"note": "   "}).status_code == 200
    assert _blocks(store)[0]["release_note"] is None
