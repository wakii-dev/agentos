"""Credential readiness gate at the RUN doors + refusal audit + factory metrics
(mcp-enabler T-6/T-5, factory T-7). Real PG, real resolver.

Red when reverted:
  * ``dispatch._assert_credentials_ready`` call removed → ``test_chat_run_refused_before_any_run_row``
  * ``schedule_identity._assert_credentials_ready`` removed → ``test_schedule_firing_refused_non_retryable``
  * refusal audit without ``acting_identity`` → ``test_refusal_audit_names_requester_and_acting_as``
  * label hygiene off → ``test_factory_labels_never_carry_people_or_random_ids``
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.runtime import factory_metrics as fm
from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.intent import dispatch
from services.runtime.tools import mcp_credential_gate as gate

from ._dwf_gate_support import bind_all
from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    DEFINITION,
    OWNER,
    REQUESTER,
    RUN,
    SERVER,
    TENANT,
    WORKER,
    WORKFLOW,
    captured,
    seed,
    vault,
)


@pytest.fixture
def db(pg_store):
    with pg_store._conn() as conn:
        seed(conn)
    return pg_store


def _counter(**labels) -> float:
    return fm.FACTORY_RUNS.labels(*fm.run_labels(**labels))._value.get()


class _Store:
    def __init__(self):
        self.created: list[dict] = []

    def create_run(self, **kw):
        self.created.append(kw)
        return "run_dwf_gate"

    def set_run_status(self, *a, **k):
        raise AssertionError("no status change expected")


class _Client:
    def __init__(self):
        self.started: list = []

    async def start_workflow(self, *a, **kw):
        self.started.append((a, kw))


def _start(monkeypatch, db, store):
    monkeypatch.setattr(dispatch, "_assert_assigned", lambda *a, **k: {
        "id": WORKFLOW, "tenant_id": TENANT, "worker_id": WORKER,
        "definition_json": DEFINITION})
    plan = SimpleNamespace(params={}, plan_hash="h1")
    principal = SimpleNamespace(username=REQUESTER, tenant_id=TENANT)
    client = _Client()
    with db._conn() as conn:
        run_id = asyncio.run(dispatch.start_run(
            plan, principal=principal, store=store, client=client, workflow_id=WORKFLOW,
            worker_id=WORKER, conn=conn))
    return run_id, client


def test_chat_run_refused_before_any_run_row(monkeypatch, db):
    store = _Store()
    refused = dict(worker=WORKER, workflow=WORKFLOW, trigger="chat", outcome="refused")
    before = _counter(**refused)
    with pytest.raises(gate.CredentialNotReady) as exc:
        _start(monkeypatch, db, store)
    assert store.created == []
    assert {m["usage_id"] for m in exc.value.missing} == {"s_search_a", "s_search_b"}
    assert "tracker-search" in str(exc.value) and "Tracker" in str(exc.value)
    assert _counter(**refused) == before + 1


def test_chat_run_starts_once_bound(monkeypatch, db, vault):
    with db._conn() as conn:
        bind_all(conn, vault)
    store = _Store()
    started = dict(worker=WORKER, workflow=WORKFLOW, trigger="chat", outcome="started")
    before = _counter(**started)
    run_id, client = _start(monkeypatch, db, store)
    assert run_id == "run_dwf_gate" and len(store.created) == 1 and len(client.started) == 1
    assert _counter(**started) == before + 1


def test_schedule_firing_refused_non_retryable(monkeypatch, db):
    from temporalio.exceptions import ApplicationError

    from services.runtime import schedule_identity
    from services.runtime.workers import membership

    monkeypatch.setattr(membership, "may_run_as_subject",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason=""))
    row = {"tenant_id": TENANT, "definition_json": json.dumps(DEFINITION),
           "created_by": OWNER, "owner_role": ""}
    with pytest.raises(ApplicationError) as exc:
        schedule_identity.apply_schedule_identity(db, WORKFLOW, row, {"chain": TENANT})
    assert exc.value.type == "CredentialNotReady" and exc.value.non_retryable
    assert "tracker-search" in str(exc.value)


def test_schedule_firing_stamps_the_workflows_worker(monkeypatch, db, vault):
    """A scheduled run carries its workflow's ``worker_id`` (like a spawned one), so an
    ``item_actor_pat`` / person-PAT step can read the vault as that worker — W1-03 on a
    schedule failed 'Không xác định được nhân viên số' without it. Red when reverted."""
    from services.runtime import schedule_identity
    from services.runtime.workers import membership

    with db._conn() as conn:
        bind_all(conn, vault)
    monkeypatch.setattr(membership, "may_run_as_subject",
                        lambda *a, **k: SimpleNamespace(allowed=True, reason=""))
    row = {"tenant_id": TENANT, "definition_json": json.dumps(DEFINITION),
           "created_by": OWNER, "owner_role": "", "worker_id": WORKER}
    inputs = schedule_identity.apply_schedule_identity(
        db, WORKFLOW, row, {"chain": TENANT, "worker_id": "authored-elsewhere"})
    assert inputs["worker_id"] == WORKER          # the workflow's worker, not an authored value


def test_handoff_door_function_refuses_and_passes(db, vault):
    """``start_handoff_run`` (C-run) calls :func:`assert_run_ready` with the TARGET."""
    with pytest.raises(gate.CredentialNotReady):
        gate.assert_run_ready(db, tenant_id=TENANT, workflow_id=WORKFLOW)
    with db._conn() as conn:
        bind_all(conn, vault)
    gate.assert_run_ready(db, tenant_id=TENANT, workflow_id=WORKFLOW)   # reads the row


def test_tenantless_run_with_mcp_is_refused_without_mcp_allowed(db):
    with pytest.raises(gate.CredentialNotReady):
        gate.assert_run_ready(db, tenant_id="", workflow_id="wf_x", definition=DEFINITION)
    gate.assert_run_ready(db, tenant_id="", workflow_id="wf_x",
                          definition={"steps": [{"id": "a", "type": "approval"}]})


@pytest.mark.asyncio
async def test_refusal_audit_names_requester_and_acting_as(db, vault, captured):
    ctx = {"store": db, "run_id": RUN, "vars": {"chain": TENANT}, "vault": vault,
           "inputs": {"initiator": REQUESTER, "worker_id": WORKER}}
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await mcp_call_mod.mcp_call(ctx, run_id=RUN, step_id="s_search_a", server=SERVER,
                                    tool="search", arguments={"q": "x"}, idempotency="none")
    assert captured == []                                   # refused before the network
    with db._conn() as conn:
        audit = db._fetchone(conn, "SELECT payload_json FROM audit_events WHERE "
                             "event_type = 'tool.call.failed'", ())
    payload = audit["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert (payload["requester"], payload["acting_as"], payload["token_strategy"],
            payload["reason"]) == (REQUESTER, OWNER, "skill_owner_secret", "auth")


def test_factory_labels_never_carry_people_or_random_ids():
    assert fm.run_labels(worker="wk_a.fptshop", workflow="wf_eph_1a2b3c", trigger="cron",
                         outcome="x") == ("wk_a.fptshop", "ephemeral", "other", "other")
    assert fm.run_labels(worker="Nguyễn Văn A", workflow="pat-AAAA BBBB",
                         trigger="ticket", outcome="started")[:2] == ("other", "other")
    assert fm.run_labels(worker=None, workflow="", trigger="handoff",
                         outcome="succeeded") == ("none", "none", "handoff", "succeeded")
    fm.record_suggestion(workflow="wf_ams_w1_02", decision="edited")
    assert fm.FACTORY_SUGGESTIONS.labels("wf_ams_w1_02", "edited")._value.get() >= 1


def test_factory_series_are_exposed():
    from prometheus_client import generate_latest

    fm.record_run(worker=WORKER, workflow=WORKFLOW, trigger="schedule", outcome="started")
    text = generate_latest().decode()
    assert "agentos_factory_runs_total{" in text
    assert "agentos_factory_suggestions_total" in text
