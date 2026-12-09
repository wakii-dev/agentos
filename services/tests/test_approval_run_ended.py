"""A run that ended waits for no decision (#2111).

Live evidence (dev EKS, 2026-11-15): ``appr_9615e2c8b61d4567`` stayed ``pending`` in the
``ams.approver`` inbox after ``POST /runs/run_072a3b92c2574a93/cancel`` set the run
``cancelled``. Root: ``Store.set_run_status`` — the ONE run-status writer — closed the
run's login waits (#1616) but never its approvals, and ``/decide`` never looked at the run.

Red when reverted (each gate on its own):
  * drop ``close_open_approvals`` from ``Store.set_run_status`` →
    ``test_every_terminal_run_status_closes_its_pending_approvals`` /
    ``test_cancel_route_takes_the_card_out_of_the_inbox`` fail;
  * drop ``cancelled`` from ``store._TERMINAL_STATUSES`` →
    ``test_a_late_decision_cannot_reopen_a_closed_approval`` fails;
  * drop ``refuse_if_run_ended`` from ``routes_approvals._decidable`` →
    ``test_decide_on_a_pending_row_of_an_ended_run_is_409`` / ``test_options_*`` /
    ``test_decide_refusal_*`` / ``test_chat_card_*`` fail;
  * drop the post-write ``refuse_if_run_ended`` in ``routes_approvals.decide`` →
    ``test_a_cancel_racing_the_decision_is_409_not_a_fake_pending`` fails;
  * drop ``_RUN_PARKED_STATUSES`` from ``Store.reap_stale_runs`` →
    ``test_the_reaper_never_fails_a_parked_run`` fails (a parked run's workflow still
    waits: reaping it would close the approval under a live workflow);
  * drop the backfill / reaper exclusion from ``migrations/approvals_run_ended.py`` →
    ``test_migration_*`` fail.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import Principal, make_dev_token
from services.runtime.store import _RUN_TERMINAL_STATUSES, REAPED_ERROR_PREFIX


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _approver() -> Principal:
    return Principal(username="finance.approver", email="", name="",
                     roles=["finance.approver"], groups=[], tenant_id="fptshop")


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    from services.api import routes_runs

    async def _no_temporal():  # dev path: no durable engine to cancel
        return None

    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    monkeypatch.setattr(routes_runs, "_get_temporal_client", _no_temporal)
    return pg_store


def _seed(store, *, step: str = "manager_approval",
          status: str = "awaiting_approval") -> tuple[str, str]:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_run_ended", "n", "published"))
    run_id = store.create_run("wf_run_ended", "1", {"chain": "fptshop"},
                              workspace="/tmp/ws", initiator="finance.lead")
    store.set_run_status(run_id, status)
    return run_id, store.create_approval(run_id, step, "finance.approver", {})


def _end_behind_the_writer(store, run_id: str, status: str = "failed",
                           error: str | None = "boom") -> None:
    """A row left before #2111: the run ended without the closing write."""
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET status=%s, error=%s WHERE run_id=%s",
                    (status, error, run_id))


def _closed_audits(store, run_id: str) -> list[dict]:
    return [e["payload"] for e in store.list_audit_for_run(run_id)
            if e["event_type"] == "approval.cancelled"]


# ── the one writer closes the approval ──────────────────────────────────────

@pytest.mark.parametrize("terminal", _RUN_TERMINAL_STATUSES)
def test_every_terminal_run_status_closes_its_pending_approvals(store, terminal):
    run_id, appr = _seed(store)
    decided = store.create_approval(run_id, "earlier_step", "finance.approver", {})
    store.decide_approval(decided, "approved", decided_by="finance.approver")

    store.set_run_status(run_id, terminal)

    row = store.get_approval(appr)
    assert row["status"] == "cancelled"
    assert row["terminal"] is True
    assert row["decided_by"] == "system:run_ended"
    assert row["comment"] is None  # the approver's note field stays empty
    # A decision already taken is history — never rewritten.
    assert store.get_approval(decided)["status"] == "approved"
    assert _closed_audits(store, run_id) == [
        {"approval_id": appr, "step_id": "manager_approval", "reason": f"run_{terminal}"}]


@pytest.mark.parametrize("live", ["running", "awaiting_approval", "awaiting_login"])
def test_a_live_run_keeps_its_approval_open(store, live):
    run_id, appr = _seed(store)
    store.set_run_status(run_id, live)
    assert store.get_approval(appr)["status"] == "pending"


def test_cancel_route_takes_the_card_out_of_the_inbox(client, store):
    run_id, appr = _seed(store)
    r = client.post(f"/runs/{run_id}/cancel", headers=_bearer("finance.lead"))
    assert r.status_code == 200, r.text
    assert store.get_approval(appr)["status"] == "cancelled"
    pending = client.get("/approvals?status=pending", headers=_bearer("finance.approver"))
    assert pending.status_code == 200, pending.text
    assert appr not in {a["approval_id"] for a in pending.json()}


def test_a_late_decision_cannot_reopen_a_closed_approval(store):
    """The store's quorum machine treats ``cancelled`` as settled (race behind the gate)."""
    run_id, appr = _seed(store)
    store.set_run_status(run_id, "cancelled")
    result = store.decide_approval(appr, "approved", decided_by="finance.approver")
    assert result["terminal"] is False
    assert store.get_approval(appr)["status"] == "cancelled"


# ── the stale-run reaper spares a parked run ────────────────────────────────

def test_the_reaper_never_fails_a_parked_run(store):
    parked, appr = _seed(store)
    waiting_login, _ = _seed(store, step="other", status="awaiting_login")
    orphan, _ = _seed(store, step="third", status="running")
    old = store._now() - timedelta(hours=5)
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET started_at=%s WHERE run_id = ANY(%s)",
                    (old, [parked, waiting_login, orphan]))
        store._exec(c, "UPDATE audit_events SET created_at=%s WHERE run_id = ANY(%s)",
                    (old, [parked, waiting_login, orphan]))  # #2948: reaper reads last activity

    assert store.reap_stale_runs(stale_seconds=4 * 3600) == [orphan]

    assert store.get_run(parked)["status"] == "awaiting_approval"
    assert store.get_approval(appr)["status"] == "pending"
    assert store.get_run(waiting_login)["status"] == "awaiting_login"
    reaped = store.get_run(orphan)
    assert reaped["status"] == "failed"
    assert reaped["error"].startswith(REAPED_ERROR_PREFIX)


# ── the decide-side gate (409 APPROVAL_RUN_ENDED) ───────────────────────────

def test_decide_on_a_closed_approval_is_409_and_writes_nothing(client, store):
    run_id, appr = _seed(store)
    store.set_run_status(run_id, "cancelled")
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer("finance.approver"))
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "APPROVAL_RUN_ENDED"
    assert body["type"].endswith("/approval-run-ended")
    row = store.get_approval(appr)
    assert row["status"] == "cancelled" and row["signatures"] == []


def test_decide_on_a_pending_row_of_an_ended_run_is_409(client, store):
    """Pre-write gate (``_decidable``): a row the closing write never reached."""
    run_id, appr = _seed(store)
    _end_behind_the_writer(store, run_id)
    r = client.post(f"/approvals/{appr}/decide", json={"status": "rejected"},
                    headers=_bearer("finance.approver"))
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "APPROVAL_RUN_ENDED"
    assert store.get_approval(appr)["status"] == "pending"


def test_a_pending_row_of_a_reaped_run_stays_decidable(client, store):
    """Before #2111 the reaper also failed PARKED runs whose workflow still waits; such a
    row is not 'ended' (``run_waits.run_has_ended``) — the approver can still decide it."""
    run_id, appr = _seed(store)
    _end_behind_the_writer(store, run_id, error=f"{REAPED_ERROR_PREFIX} (no terminal …)")
    r = client.post(f"/approvals/{appr}/decide", json={"status": "rejected",
                    "reason_note": "Không đúng quy định, từ chối."},
                    headers=_bearer("finance.approver"))
    assert r.status_code != 409, r.text
    assert store.get_approval(appr)["status"] == "rejected"


def test_a_cancel_racing_the_decision_is_409_not_a_fake_pending(client, store, monkeypatch):
    """Post-write gate (``decide``): the run is cancelled between ``_decidable`` and the
    row lock — the store no-ops on the closed row; the route must not answer 'pending'."""
    run_id, appr = _seed(store)
    real = store.decide_approval

    def cancel_then_decide(*a, **kw):
        store.set_run_status(run_id, "cancelled")
        return real(*a, **kw)

    monkeypatch.setattr(store, "decide_approval", cancel_then_decide)
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer("finance.approver"))
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "APPROVAL_RUN_ENDED"
    assert store.get_approval(appr)["status"] == "cancelled"


def test_options_of_an_ended_run_are_409(client, store):
    run_id, appr = _seed(store)
    _end_behind_the_writer(store, run_id)
    r = client.get(f"/approvals/{appr}/options/role", headers=_bearer("finance.approver"))
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "APPROVAL_RUN_ENDED"


def test_decide_refusal_names_the_ended_run(store):
    from services.api.routes_approvals import decide_refusal

    run_id, appr = _seed(store)
    assert decide_refusal(store, appr, _approver()) is None  # live run: may decide
    _end_behind_the_writer(store, run_id)
    assert "đã kết thúc" in (decide_refusal(store, appr, _approver()) or "")


def test_chat_card_of_an_ended_run_offers_no_button(store):
    from services.api import _kb_chat_viewer
    from services.runtime.ai import chat_cards

    run_id, appr = _seed(store)
    card = chat_cards.approval_from_row(store.get_approval(appr))
    _end_behind_the_writer(store, run_id)
    (seen,) = _kb_chat_viewer.viewer_cards([card], _approver(), store=store)
    assert seen["can_decide"] is False
    assert "đã kết thúc" in (seen.get("blocked_reason") or "")


# ── migration: old CHECK → widened; backfill only genuinely ended runs ─────

def test_migration_widens_the_old_check_and_closes_only_ended_runs(pg_store):
    from services.runtime.migrations import approvals_run_ended

    cancelled_run, closed = _seed(pg_store)
    reaped_run, reaped_appr = _seed(pg_store, step="reaped_step")
    live_run, live_appr = _seed(pg_store, step="other_step")
    _end_behind_the_writer(pg_store, cancelled_run, "cancelled", "Cancelled by user")
    _end_behind_the_writer(pg_store, reaped_run, "failed", f"{REAPED_ERROR_PREFIX} (4h)")
    with pg_store._conn() as c:  # a database from before #2111: the 3-value CHECK
        pg_store._exec(c, "ALTER TABLE approvals DROP CONSTRAINT chk_approvals_status")
        pg_store._exec(c, "ALTER TABLE approvals ADD CONSTRAINT chk_approvals_status "
                          "CHECK (status IN ('pending', 'approved', 'rejected'))")
    with pg_store._conn() as c:
        approvals_run_ended.apply_postgres(c)
        approvals_run_ended.apply_postgres(c)  # idempotent

    with pg_store._conn() as c:
        (defn,) = pg_store._fetchone(
            c, "SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
               "WHERE conname='chk_approvals_status'").values()
    assert "cancelled" in defn
    row = pg_store.get_approval(closed)
    assert row["status"] == "cancelled" and row["decided_by"] == "system:run_ended"
    assert _closed_audits(pg_store, cancelled_run) == [
        {"approval_id": closed, "step_id": "manager_approval", "reason": "run_cancelled"}]
    assert pg_store.get_approval(reaped_appr)["status"] == "pending"
    assert pg_store.get_approval(live_appr)["status"] == "pending"
    assert pg_store.get_run(live_run)["status"] == "awaiting_approval"
