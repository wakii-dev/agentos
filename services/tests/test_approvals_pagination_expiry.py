"""Approvals: 7-day deadline, one page at a time, fast list (spec approvals-pagination-expiry).

Red when reverted:
  * drop ``expires_at`` from ``Store.create_approval`` → ``test_a_new_approval_carries_its_deadline``;
  * drop the step ``ttl_hours`` lookup in ``approval_expiry.ttl_hours_for`` →
    ``test_a_step_ttl_overrides_the_platform_ttl``;
  * drop ``approvals_decider`` from ``Store.set_run_status`` / ``close_open_approvals`` →
    ``test_the_sweep_ends_the_run_and_closes_the_card_as_expired`` (decider ``system:run_ended``);
  * drop the ``expires_at < now`` bound in ``approval_expiry.overdue_runs`` →
    ``test_the_sweep_leaves_a_card_inside_its_deadline``;
  * drop the backfill in ``migrations/approvals_expiry.py`` → ``test_migration_*``;
  * drop ``expiring_first`` / ``with_expiry`` in ``_approval_list.read_list`` →
    ``test_pending_list_puts_the_expiring_card_first``;
  * drop ``page`` (``limit``) in ``read_list`` → ``test_a_page_holds_at_most_limit_rows_*``;
  * drop the pending-only guard / the memo in ``with_actor_readiness`` →
    ``test_readiness_checks_pending_rows_once_per_person``;
  * drop the ``sot_cache`` in ``directory_subject.subject_of`` →
    ``test_subject_of_asks_the_directory_once``.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.approval_expiry import EXPIRED_DECIDER


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    from services.api import routes_approvals

    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: pg_store)
    return pg_store


def _run(store, wf: str = "wf_expiry") -> str:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (wf, "n", "published"))
    run_id = store.create_run(wf, "1", {"chain": "fptshop"}, workspace="/tmp/ws",
                              initiator="finance.lead")
    store.set_run_status(run_id, "awaiting_approval")
    return run_id


def _approval(store, *, step: str = "approve", age_hours: float = 0) -> tuple[str, str]:
    run_id = _run(store)
    appr = store.create_approval(run_id, step, "finance.approver", {})
    if age_hours:
        back = timedelta(hours=age_hours)
        with store._conn() as c:
            store._exec(c, "UPDATE approvals SET created_at = created_at - %s, "
                           "expires_at = expires_at - %s WHERE approval_id = %s",
                        (back, back, appr))
    return run_id, appr


def _raw(store, appr: str) -> dict:
    with store._conn() as c:
        return dict(store._fetchone(c, "SELECT * FROM approvals WHERE approval_id = %s", (appr,)))


# ── the deadline ────────────────────────────────────────────────────────────

def test_a_new_approval_carries_its_deadline(store):
    _run_id, appr = _approval(store)
    row = _raw(store, appr)
    assert row["expires_at"] - row["created_at"] == timedelta(hours=168)


def test_the_platform_ttl_is_config(store, monkeypatch):
    monkeypatch.setenv("AGENTOS_APPROVAL_TTL_HOURS", "5")
    _run_id, appr = _approval(store)
    row = _raw(store, appr)
    assert row["expires_at"] - row["created_at"] == timedelta(hours=5)


def test_a_step_ttl_overrides_the_platform_ttl(store, monkeypatch):
    from services.runtime import approval_expiry, approval_step_policy

    monkeypatch.setattr(approval_step_policy, "current_policy",
                        lambda conn, **k: {"id": -1} if k["step_id"] == "short" else None)
    monkeypatch.setattr(approval_expiry, "_step_ttl_hours", lambda conn, policy_id: 12)
    run_id = _run(store)
    assert approval_expiry.ttl_hours_for(store, run_id, "short") == 12
    assert approval_expiry.ttl_hours_for(store, run_id, "other") == 168


# ── the sweep ───────────────────────────────────────────────────────────────

def test_the_sweep_ends_the_run_and_closes_the_card_as_expired(store):
    from services.runtime.approval_expiry import EXPIRED_RUN_ERROR, expire_overdue

    run_id, appr = _approval(store, age_hours=169)
    assert expire_overdue(store) == [run_id]

    run = store.get_run(run_id)
    assert run["status"] == "cancelled" and run["error"] == EXPIRED_RUN_ERROR
    row = store.get_approval(appr)
    assert row["status"] == "cancelled" and row["decided_by"] == EXPIRED_DECIDER
    audits = [e["payload"] for e in store.list_audit_for_run(run_id)
              if e["event_type"] == "approval.cancelled"]
    assert audits == [{"approval_id": appr, "step_id": "approve", "reason": "expired"}]
    assert expire_overdue(store) == []  # idempotent


def test_the_sweep_leaves_a_card_inside_its_deadline(store):
    from services.runtime.approval_expiry import expire_overdue

    run_id, appr = _approval(store, age_hours=100)
    assert expire_overdue(store) == []
    assert store.get_approval(appr)["status"] == "pending"
    assert store.get_run(run_id)["status"] == "awaiting_approval"


def test_a_run_that_ended_otherwise_keeps_the_run_ended_reason(store):
    run_id, appr = _approval(store)
    store.set_run_status(run_id, "failed", error="boom")
    assert store.get_approval(appr)["decided_by"] == "system:run_ended"


def test_the_sweep_cancels_the_durable_workflow(store):
    import asyncio

    from services.api import _run_lifecycle_service
    from services.api._approval_expiry_sweep import sweep_expired_approvals

    run_id, _appr = _approval(store, age_hours=200)
    cancelled: list[str] = []

    class _Handle:
        def __init__(self, rid): self.rid = rid
        async def cancel(self): cancelled.append(self.rid)

    class _Client:
        def get_workflow_handle(self, rid): return _Handle(rid)

    async def _client():
        return _Client()

    assert _run_lifecycle_service  # the helper the «Huỷ» route uses
    assert asyncio.run(sweep_expired_approvals(store, _client)) == [run_id]
    assert cancelled == [run_id]


# ── migration ───────────────────────────────────────────────────────────────

def test_migration_backfills_pending_rows_from_their_creation(store):
    from services.runtime.migrations.approvals_expiry import apply_postgres

    _run_id, appr = _approval(store)
    _r2, decided = _approval(store, step="decided")
    store.decide_approval(decided, "approved", decided_by="finance.approver")
    with store._conn() as c:
        store._exec(c, "UPDATE approvals SET expires_at = NULL", ())
    with store._conn() as c:
        apply_postgres(c, ttl_hours=168)
        apply_postgres(c, ttl_hours=168)  # twice: no error, no change
    row = _raw(store, appr)
    assert row["expires_at"] - row["created_at"] == timedelta(hours=168)
    assert _raw(store, decided)["expires_at"] is None  # history is never touched


# ── the list ────────────────────────────────────────────────────────────────

def test_pending_list_puts_the_expiring_card_first(client, store):
    _r1, fresh = _approval(store, step="fresh")
    _r2, soon = _approval(store, step="soon", age_hours=150)
    r = client.get("/approvals?status=pending", headers=_bearer("admin.platform"))
    assert r.status_code == 200, r.text
    rows = r.json()
    ids = [a["approval_id"] for a in rows]
    assert ids.index(soon) < ids.index(fresh)
    by_id = {a["approval_id"]: a for a in rows}
    assert by_id[soon]["expiring_soon"] is True
    assert by_id[fresh]["expiring_soon"] is False


def test_a_cancelled_card_says_why(client, store):
    from services.runtime.approval_expiry import expire_overdue

    _r1, expired = _approval(store, step="late", age_hours=200)
    r2, ended = _approval(store, step="ended")
    expire_overdue(store)
    store.set_run_status(r2, "failed", error="boom")
    r = client.get("/approvals?state=cancelled&limit=10", headers=_bearer("admin.platform"))
    assert r.status_code == 200, r.text
    reasons = {a["approval_id"]: a["cancel_reason"] for a in r.json()["items"]}
    assert reasons[expired] == "expired" and reasons[ended] == "run_ended"


def test_a_page_holds_at_most_limit_rows_and_pages_do_not_overlap(client, store):
    made = []
    for i in range(7):
        run_id, appr = _approval(store, step=f"s{i}")
        store.decide_approval(appr, "approved", decided_by="finance.approver")
        made.append(appr)
    seen: list[str] = []
    cursor = None
    for _ in range(5):
        url = "/approvals?status=approved&limit=3" + (f"&cursor={cursor}" if cursor else "")
        r = client.get(url, headers=_bearer("admin.platform"))
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body["items"]) <= 3
        seen += [a["approval_id"] for a in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen))
    assert set(made) <= set(seen)


def test_without_limit_the_list_stays_a_plain_array(client, store):
    _approval(store)
    r = client.get("/approvals?status=pending", headers=_bearer("admin.platform"))
    assert r.status_code == 200 and isinstance(r.json(), list)


@pytest.mark.parametrize("query", ["state=bogus", "limit=0", "limit=51", "cursor=%25%25",
                                   "limit=10&cursor=bm90LWpzb24"])
def test_bad_page_parameters_are_422(client, store, query):
    r = client.get(f"/approvals?{query}", headers=_bearer("admin.platform"))
    assert r.status_code == 422, r.text


# ── speed: readiness + directory cache ──────────────────────────────────────

def test_readiness_checks_pending_rows_once_per_person(monkeypatch, store):
    from services.api import _approval_actor_ready as ar

    calls: list[tuple] = []

    def fake_gap(conn, tenant_id, ref, server):
        calls.append((tenant_id, ref, server))
        return None

    monkeypatch.setattr(ar, "_gap_of", fake_gap)
    monkeypatch.setattr(ar, "_tenant_of", lambda store, appr: "fptshop")
    row = {"run_id": "r", "payload": {"planned_actions": [
        {"actor": "item", "actor_ref": "mon@x.vn", "server": "jira"}]}}
    rows = [{**row, "approval_id": f"a{i}", "status": "pending"} for i in range(50)]
    rows.append({**row, "approval_id": "done", "status": "rejected"})
    out = ar.with_actor_readiness(store, rows)
    assert calls == [("fptshop", "mon@x.vn", "jira")]
    assert ar.READINESS_KEY not in out[-1]


def test_subject_of_asks_the_directory_once(monkeypatch):
    from services.runtime import directory_subject as ds

    asked: list[str] = []
    monkeypatch.setattr(ds, "find_enabled_user_by_email",
                        lambda e: asked.append(e) or {"username": "mon"})
    assert [ds.subject_of("Mon@X.vn") for _ in range(5)] == ["mon"] * 5
    assert asked == ["Mon@X.vn"]


# ── review pass 2 (P1 / P2) ─────────────────────────────────────────────────

def test_the_sweep_never_cancels_a_run_decided_after_it_was_picked(store, monkeypatch):
    """P1: the run is picked as overdue, then decided before the sweep claims it."""
    from services.runtime import approval_expiry

    run_id, appr = _approval(store, age_hours=200)
    real = approval_expiry.overdue_runs

    def picked_then_decided(st, **kw):
        ids = real(st, **kw)
        store.decide_approval(appr, "approved", decided_by="finance.approver")
        return ids

    monkeypatch.setattr(approval_expiry, "overdue_runs", picked_then_decided)
    assert approval_expiry.expire_overdue(store) == []
    assert store.get_approval(appr)["status"] == "approved"
    assert store.get_run(run_id)["status"] == "awaiting_approval"


def test_a_stale_card_of_an_ended_run_is_closed_and_frees_the_sweep(store):
    """P2: a run already ended with a card still pending past its deadline."""
    from services.runtime.approval_expiry import expire_overdue

    run_id, appr = _approval(store, age_hours=200)
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET status='failed' WHERE run_id=%s", (run_id,))
    expire_overdue(store)
    assert store.get_approval(appr)["status"] == "cancelled"
    assert expire_overdue(store) == []


def test_a_failed_policy_read_never_blocks_the_card(store, monkeypatch):
    from services.runtime import approval_expiry

    def boom(*a, **k):
        raise RuntimeError("policy table down")

    monkeypatch.setattr(approval_expiry, "ttl_hours_for", boom)
    _run_id, appr = _approval(store)
    row = _raw(store, appr)
    assert row["expires_at"] - row["created_at"] == timedelta(hours=168)


def test_subject_of_does_not_cache_an_unknown_email(monkeypatch):
    from services.runtime import directory_subject as ds

    found = {"v": None}
    monkeypatch.setattr(ds, "find_enabled_user_by_email", lambda e: found["v"])
    assert ds.subject_of("new@x.vn") is None
    found["v"] = {"username": "newbie"}
    assert ds.subject_of("new@x.vn") == "newbie"
