"""Tests for the 2026-06-25 daily-workflow UX bug fixes.

- #2  POST /sessions/{id}/bind-worker — attended session→worker binding (the primitive
      behind the failed-run "choose/create a session for this step" flow).
- #6  store.reap_stale_runs — backstop that fails runs orphaned in 'running'.
(#1/#5 — SessionNotBoundError non_retryable — covered in test_recording_fetch.py.)
"""
import datetime

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token


@pytest.fixture
def client():
    return TestClient(app)


def _tok(username: str = "finance.lead") -> str:
    return make_dev_token(username)


def _start_session(client: TestClient, tok: str) -> str:
    r = client.post(
        "/sessions/start",
        json={"name": "bugfix-test", "source_system": "fptshop"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200, r.text
    return r.json()["session_id"]


# ── #2 bind-worker endpoint ────────────────────────────────────────────────────

def test_bind_worker_binds_and_returns_bound(client):
    tok = _tok()
    sid = _start_session(client, tok)
    r = client.post(
        f"/sessions/{sid}/bind-worker",
        json={"worker_id": "frt_sale_transaction_report"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "bound"
    assert body["session_id"] == sid
    assert body["worker_id"] == "frt_sale_transaction_report"


def test_bind_worker_rejects_blank_worker_id(client):
    tok = _tok()
    sid = _start_session(client, tok)
    r = client.post(f"/sessions/{sid}/bind-worker", json={"worker_id": "   "},
                    headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 422


def test_bind_worker_404_unknown_session(client):
    tok = _tok()
    r = client.post("/sessions/sess_does_not_exist/bind-worker", json={"worker_id": "a"},
                    headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 404


def test_bind_worker_403_not_owner(client):
    # Owner creates a session; a DIFFERENT user may not bind it (fail-closed).
    sid = _start_session(client, _tok("finance.lead"))
    r = client.post(f"/sessions/{sid}/bind-worker", json={"worker_id": "a"},
                    headers={"Authorization": f"Bearer {_tok('finance.auditor')}"})
    assert r.status_code in (403, 404)  # 404 if tenant-scoped read hides it, else 403


# ── #6 stale-run reaper ───────────────────────────────────────────────────────

def _backdate(pg_store, run_id: str, hours: float) -> None:
    """The run started ``hours`` ago AND did nothing since (#2948: the reaper reads the last
    audit event of the run too, so an "orphan" must have no recent one)."""
    old = pg_store._now() - datetime.timedelta(hours=hours)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE runs SET started_at=%s WHERE run_id=%s", (old, run_id))
        pg_store._exec(c, "UPDATE audit_events SET created_at=%s WHERE run_id=%s", (old, run_id))


def _seed_workflow(pg_store, wf_id: str = "wf_reaptest") -> str:
    """Minimal active workflow so the runs FK (runs.workflow_id → workflows.id) holds."""
    with pg_store._conn() as c:
        pg_store._exec(c, "DELETE FROM workflows WHERE id=%s", (wf_id,))
        pg_store._exec(
            c,
            "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) "
            "VALUES (%s, 'Reap Test WF', '1.0.0', 'published', 'seed', 'fptshop')",
            (wf_id,),
        )
    return wf_id


def test_reap_stale_runs_fails_orphaned_and_spares_fresh(pg_store):
    wf = _seed_workflow(pg_store)
    stale = pg_store.create_run(wf, "1.0.0", {"chain": "fptshop"}, "/tmp", "finance.lead")
    fresh = pg_store.create_run(wf, "1.0.0", {"chain": "fptshop"}, "/tmp", "finance.lead")
    _backdate(pg_store, stale, hours=5)  # past the 4h threshold

    reaped = pg_store.reap_stale_runs(stale_seconds=4 * 3600)

    assert reaped == [stale]
    assert pg_store.get_run(stale)["status"] == "failed"
    # The fresh (recently started) run is NEVER reaped.
    assert pg_store.get_run(fresh)["status"] != "failed"


def test_reap_stale_runs_is_idempotent(pg_store):
    wf = _seed_workflow(pg_store, "wf_reaptest_idem")
    rid = pg_store.create_run(wf, "1.0.0", {"chain": "fptshop"}, "/tmp", "finance.lead")
    _backdate(pg_store, rid, hours=9)
    assert pg_store.reap_stale_runs(stale_seconds=4 * 3600) == [rid]
    # Already terminal → a second pass reaps nothing (and never clobbers).
    assert pg_store.reap_stale_runs(stale_seconds=4 * 3600) == []
    assert pg_store.get_run(rid)["status"] == "failed"


def test_reap_stale_runs_spares_a_run_that_just_resumed_after_a_long_wait(pg_store):
    """#2948: a card waited 5 h, the decision put the run back to 'running' a minute ago — an
    old ``started_at`` alone must not make it an orphan."""
    wf = _seed_workflow(pg_store, "wf_reaptest_resumed")
    rid = pg_store.create_run(wf, "1.0.0", {"chain": "fptshop"}, "/tmp", "finance.lead")
    _backdate(pg_store, rid, hours=5)
    pg_store.audit(run_id=rid, event_type="approval.rejected", actor="finance.lead")

    assert pg_store.reap_stale_runs(stale_seconds=4 * 3600) == []
    assert pg_store.get_run(rid)["status"] != "failed"


def test_reap_stale_runs_still_reaps_a_run_with_no_activity_for_the_window(pg_store):
    wf = _seed_workflow(pg_store, "wf_reaptest_silent")
    rid = pg_store.create_run(wf, "1.0.0", {"chain": "fptshop"}, "/tmp", "finance.lead")
    _backdate(pg_store, rid, hours=5)           # last audit event is as old as the start

    assert pg_store.reap_stale_runs(stale_seconds=4 * 3600) == [rid]
    assert "no activity for 4h" in pg_store.get_run(rid)["error"]
