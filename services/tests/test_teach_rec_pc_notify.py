"""Review patch PC (spec teach-recorded-workflow-e2e R-14 / R-15): notify + run summary.

Real migrated PostgreSQL (``pg_store``) and the real FPT Chat client behind an
``httpx.MockTransport`` (same harness as ``test_teach_rec_notify``). Each test is red
when the fix it names is reverted:

* NE-1 — a transient fault BEFORE the send never leaves a ``sending`` row: it is
  retried in-activity (backoff + jitter) and then fails loud; the retry sends;
* NE-4 — a timeout after the request left is ``ambiguous`` (row stays ``sending``,
  never re-sent); a connect failure is a definite refusal (``failed``, retry sends);
* NE-9 — the Keycloak lookup runs with no database transaction open;
* NE-2 — the workflow owner opens the summary of a SCHEDULED run (one run-owner rule
  for the sender and the access gate); a co-tenant stranger still cannot;
* NE-12 — the GET backstop summarises numbers only (no narrative model call);
* NE-10 — the recipient-domain admin audit row carries the tenant.
"""
from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest

from services.tests.test_teach_rec_notify import OWNER, STEP, TENANT, _audits, _run, _seed
from services.tests.test_teach_rec_notify import fptchat  # noqa: F401 — fixture


@pytest.fixture(autouse=True)
def _no_backoff_sleep(monkeypatch):
    from services.runtime.activities import notify_send as ns

    monkeypatch.setattr(ns, "PREPARE_BASE_DELAY_S", 0.0)


def _ledger(store, run_id: str):
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status, attempts, error FROM notify_sends "
                                 "WHERE run_id=%s AND step_id=%s", (run_id, STEP))
    return dict(row) if row else None


# ── NE-1 ─────────────────────────────────────────────────────────────────────

def test_a_transient_fault_while_composing_is_retried_and_the_message_is_sent(
        pg_store, fptchat, monkeypatch):  # noqa: F811
    from services.runtime import run_summary

    sent, _ = fptchat
    run_id = _seed(pg_store)
    real, calls = run_summary.compute_numbers, []

    def flaky(*args, **kwargs):  # e.g. a MinIO blip reading the reconcile frame
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("object storage unreachable")
        return real(*args, **kwargs)

    monkeypatch.setattr(run_summary, "compute_numbers", flaky)
    out = _run(pg_store, run_id)
    assert out["notify_receipt"]["status"] == "sent"
    assert len(sent) == 1 and len(calls) == 2
    assert _ledger(pg_store, run_id)["status"] == "sent"


def test_a_persistent_fault_fails_loud_without_claiming_and_the_next_attempt_sends(
        pg_store, fptchat, monkeypatch):  # noqa: F811
    from services.runtime import run_summary
    from services.runtime.activities import notify_send as ns

    sent, _ = fptchat
    run_id = _seed(pg_store)
    real = run_summary.portal_run_link
    monkeypatch.setattr(run_summary, "portal_run_link",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("db read failed")))
    with pytest.raises(RuntimeError, match="NOTIFY_RETRY_EXHAUSTED"):
        _run(pg_store, run_id)
    assert sent == []
    assert _ledger(pg_store, run_id) is None  # nothing claimed ⇒ nothing to misread
    assert ns.PREPARE_ATTEMPTS == 3
    monkeypatch.setattr(run_summary, "portal_run_link", real)
    assert _run(pg_store, run_id)["notify_receipt"]["status"] == "sent"  # Temporal retry
    assert len(sent) == 1


# ── NE-4 ─────────────────────────────────────────────────────────────────────

def _transport_raising(monkeypatch, exc: Exception, sent: list) -> None:
    from services.integrations.fptchat import client as fc

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        raise exc

    monkeypatch.setattr(fc.httpx, "HTTPTransport", lambda **_: httpx.MockTransport(handler))


def test_a_read_timeout_is_ambiguous_and_never_re_sent(pg_store, fptchat, monkeypatch):  # noqa: F811
    from services.notifications import service

    _sent, _ = fptchat
    posts: list = []
    _transport_raising(monkeypatch, httpx.ReadTimeout("slow bot"), posts)
    run_id = _seed(pg_store)
    before = service.NOTIFY_SEND_TOTAL.labels("fptchat", "ambiguous")._value.get()
    out = _run(pg_store, run_id)
    assert out["notify_receipt"]["status"] == "ambiguous"
    row = _ledger(pg_store, run_id)
    assert row["status"] == "sending" and row["error"] == "FPTChatTimeoutError"
    assert service.NOTIFY_SEND_TOTAL.labels("fptchat", "ambiguous")._value.get() == before + 1
    again = _run(pg_store, run_id)  # a re-executed step must not POST a second time
    assert again["notify_receipt"]["status"] == "ambiguous"
    assert len(posts) == 1
    assert [a["event_type"] for a in _audits(pg_store, run_id, "notify.send.")] == [
        "notify.send.ambiguous", "notify.send.duplicate"]


def test_a_connect_failure_is_a_definite_refusal_and_the_retry_sends(
        pg_store, fptchat, monkeypatch):  # noqa: F811
    from services.integrations.fptchat import client as fc

    sent, _ = fptchat
    posts: list = []
    real_transport = fc.httpx.HTTPTransport
    _transport_raising(monkeypatch, httpx.ConnectError("refused"), posts)
    run_id = _seed(pg_store)
    with pytest.raises(RuntimeError, match="NOTIFY_SEND_FAILED"):
        _run(pg_store, run_id)
    assert _ledger(pg_store, run_id)["status"] == "failed"
    monkeypatch.setattr(fc.httpx, "HTTPTransport", real_transport)
    monkeypatch.setattr(fc, "_cb_failure_count", 0)
    assert _run(pg_store, run_id)["notify_receipt"]["status"] == "sent"
    assert len(sent) == 1


# ── NE-9 ─────────────────────────────────────────────────────────────────────

def test_the_directory_lookup_runs_with_no_transaction_open(pg_store, fptchat, monkeypatch):  # noqa: F811
    from contextlib import contextmanager

    from services.runtime.activities import notify_send as ns

    sent, _ = fptchat
    run_id = _seed(pg_store, owner_email=None)  # no stored owner row ⇒ Keycloak
    depth = {"open": 0}
    real_conn = pg_store._conn

    @contextmanager
    def counted():
        depth["open"] += 1
        try:
            with real_conn() as c:
                yield c
        finally:
            depth["open"] -= 1

    seen: list[int] = []

    def lookup(username):
        seen.append(depth["open"])
        return "owner@corp.test"

    monkeypatch.setattr(pg_store, "_conn", counted)
    monkeypatch.setattr(ns, "_keycloak_email", lookup)
    assert _run(pg_store, run_id)["notify_receipt"]["status"] == "sent"
    assert seen == [0]
    assert sent[0]["body"]["userEmails"] == ["owner@corp.test"]


# ── NE-2 ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def summary_client(pg_store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_run_summary
    from services.api.auth import make_dev_token

    app = FastAPI()
    app.include_router(routes_run_summary.router)

    def get(run_id: str, user: str):
        return TestClient(app).get(f"/runs/{run_id}/summary", headers={
            "Authorization": f"Bearer {make_dev_token(user)}"})

    with patch("services.api.app._store", pg_store):
        yield get


def test_the_workflow_owner_opens_the_summary_of_a_scheduled_run(pg_store, summary_client):
    from services.tests.test_teach_rec_summary import OTHER
    from services.tests.test_teach_rec_summary import _seed as seed_finished

    run_id = seed_finished(pg_store, run_id="run_pc_sched", initiator="scheduler")
    assert summary_client(run_id, OWNER).status_code == 200      # the person notified
    assert summary_client(run_id, OTHER).status_code == 404      # still no co-tenant leak


def test_one_run_owner_rule_for_sender_and_gate():
    from services.runtime.run_owner import run_owner

    wf = {"owner_sub": "a.owner", "created_by": "a.creator"}
    assert run_owner({"initiator": "bob"}, wf) == "bob"
    for unattended in ("scheduler", "system", "trial", "", None):
        assert run_owner({"initiator": unattended}, wf) == "a.owner"
    assert run_owner({"initiator": "scheduler"}, {"created_by": "legacy"}) == "legacy"


def test_a_persons_run_never_reads_the_workflow():
    from types import SimpleNamespace

    from services.api import routes_runs_views

    p = SimpleNamespace(username="bob", tenant_id="fptshop", roles=[], is_admin=False)
    with patch.object(routes_runs_views, "_get_store",
                      side_effect=AssertionError("no lookup for a person's run")):
        assert routes_runs_views._run_owner_access(
            {"initiator": "alice", "workflow_id": "wf", "inputs_json": {"chain": "fptshop"}},
            p) is False


# ── NE-12 ────────────────────────────────────────────────────────────────────

def test_the_read_backstop_never_calls_the_narrative_model(pg_store, summary_client):
    from services.tests.test_teach_rec_summary import _seed as seed_finished

    run_id = seed_finished(pg_store, run_id="run_pc_backstop")
    with patch("services.runtime.ai.run_summary_narrative.narrate",
               side_effect=AssertionError("model call in a request thread")):
        resp = summary_client(run_id, OWNER)
    assert resp.status_code == 200, resp.text
    assert resp.json()["narrative_status"] == "none"


# ── NE-10 ────────────────────────────────────────────────────────────────────

def test_the_domain_policy_audit_is_tenant_scoped(pg_store, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_admin_flags
    from services.api.auth import make_dev_token
    from services.api.error_handlers import register_error_handlers

    monkeypatch.setattr("services.api.app.get_store", lambda: pg_store)
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes_admin_flags.router)
    resp = TestClient(app).put(
        "/admin/notify-recipient-domains", json={"tenant_id": TENANT, "domains": ["corp.test"]},
        headers={"Authorization": f"Bearer {make_dev_token('admin.platform')}"})
    assert resp.status_code == 200, resp.text
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT tenant_id FROM audit_events WHERE "
                                    "event_type='admin.notify_recipient_domains.set'", ())
    assert dict(row)["tenant_id"] == TENANT
