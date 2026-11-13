"""T-5 (spec teach-recorded-workflow-e2e R-15 / R-18 / D-12): the notify step SENDS.

Runs on the real migrated PostgreSQL (``pg_store``) and the real FPT Chat client —
only the HTTP transport is a stub (``httpx.MockTransport``), so the circuit breaker,
rate limit, truncation and metrics are the production code. Each test is red when
the rule it names is removed:

* a spec-less ``notify`` node compiles to the ``notify_send`` activity, not ``noop``
  (TD-0662: remove the ``notify`` entry from ``ACTIVITY_BY_SKILL_TYPE`` ⇒ ``noop``);
* one send per (run, step): re-running the step sends nothing (remove ``_claim``);
* a trial never sends (remove the ``initiator == 'trial'`` branch);
* extra recipients need a guarded approval upstream (remove ``extras_approved``);
* nobody to address ⇒ the step fails loudly (no silent skip);
* a refused call leaves the row ``failed`` and the retry sends;
* every send has its metric + audit row (R-18).
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

TENANT = "fptshop"
OWNER = "finance.lead"
WF = "wf_notify_t5"
STEP = "notify_0"


def _definition(*, approval: bool = False) -> dict:
    steps = [{"id": "reconcile_0", "type": "ai_generated", "title": "Đối chiếu"}]
    if approval:
        steps.append({"id": "gate_0", "type": "approval", "title": "Duyệt",
                      "guard": "True", "depends_on": ["reconcile_0"]})
    steps.append({"id": STEP, "type": "activity", "activity": "notify_send", "title": "Báo",
                  "inputs": {}, "config": {},
                  "depends_on": ["gate_0" if approval else "reconcile_0"]})
    return {"steps": steps}


def _seed(store, *, run_id: str = "run_t5_1", initiator: str = OWNER,
          approval: bool = False, owner_email: str | None = "owner@corp.test") -> str:
    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, created_at, updated_at) VALUES "
                       "(?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO UPDATE SET "
                       "definition_json=EXCLUDED.definition_json",
                    (WF, "Quy trình mẫu", "finance", "published", TENANT, OWNER, OWNER,
                     store._json(_definition(approval=approval)), now, now))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                       "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id, TENANT, WF, "running", initiator, store._json({}), now))
        if owner_email:
            store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                           "email, role, added_by) VALUES (?,?,?,?,'owner',?) "
                           "ON CONFLICT DO NOTHING", (TENANT, WF, STEP, owner_email, OWNER))
    return run_id


def _add_extra(store, email: str) -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, "
                       "role, added_by) VALUES (?,?,?,?,'extra',?)",
                    (TENANT, WF, STEP, email, OWNER))


@pytest.fixture
def fptchat(monkeypatch):
    """Records every bot-API request; ``status`` is the HTTP status it answers with."""
    from services.integrations.fptchat import client as fc
    from services.notifications import service

    sent: list[dict] = []
    state = {"status": 200}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"path": request.url.path, "body": json.loads(request.content)})
        return httpx.Response(state["status"], json={"result": {"messageId": 42}})

    monkeypatch.setattr(fc.httpx, "HTTPTransport", lambda **_: httpx.MockTransport(handler))
    monkeypatch.setattr(service, "_is_enabled", lambda tenant_id=None: True)
    monkeypatch.setattr(fc, "_cb_failure_count", 0)
    monkeypatch.setattr(fc, "_rate_buckets", {})
    from services.runtime.activities import notify_send as ns
    monkeypatch.setattr(ns, "_keycloak_email", lambda username: None)
    return sent, state


def _run(store, run_id: str, *, initiator: str = OWNER, **config) -> dict:
    from services.runtime.activities.notify_send import notify_send

    ctx = {"run_id": run_id, "task_id": STEP, "store": store, "initiator": initiator,
           "inputs": {}, "vars": {"chain": TENANT}}
    return asyncio.run(notify_send(ctx, _step_config={"channel": "fptchat", **config}))


def _audits(store, run_id: str, prefix: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT event_type, payload_json FROM audit_events "
                                  "WHERE run_id=%s AND event_type LIKE %s ORDER BY id",
                               (run_id, prefix + "%"))
    return [dict(r) for r in rows]


def _metric(name: str, **labels) -> float:
    """One sample of OUR metric objects (not ``REGISTRY.get_sample_value``, which
    collects every registered exporter — some query a DB another test dropped)."""
    from services.integrations.fptchat import client as fc
    from services.notifications import service

    metric = {"agentos_notify_send_total": service.NOTIFY_SEND_TOTAL,
              "agentos_fptchat_errors_total": fc.FPTCHAT_ERRORS_TOTAL,
              "agentos_fptchat_request_seconds_count": fc.FPTCHAT_REQUEST_SECONDS}[name]
    for family in metric.collect():
        for sample in family.samples:
            if sample.name == name and sample.labels == labels:
                return sample.value
    return 0.0


# ── compile path (TD-0662) ───────────────────────────────────────────────────

def test_specless_notify_compiles_to_the_send_activity_not_noop():
    from services.runtime.ai.spec_workflow import build_workflow_definition
    from services.runtime.specs.step_vocab import map_designer_kind

    graph = {"nodes": [{"id": "notify_0", "type": "notify",
                        "data": {"label": "Báo", "desc": "Thông báo"}}], "edges": []}
    defn = build_workflow_definition(graph, [], workflow_id="wf_c", name="W")
    (step,) = defn["steps"]
    assert step["type"] == "activity", step
    assert step["activity"] == "notify_send"
    assert map_designer_kind("notify", has_spec=False) == "activity"
    assert map_designer_kind("notify", has_spec=True) == "activity"


def test_notify_send_is_a_registered_activity():
    from services.runtime.activities import REGISTRY as ACTIVITIES

    assert "notify_send" in ACTIVITIES


# ── the activity ─────────────────────────────────────────────────────────────

def test_sends_once_to_the_owner_with_summary_and_link(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store)
    before = _metric("agentos_notify_send_total", channel="fptchat", outcome="sent")
    out = _run(pg_store, run_id)
    assert out["notify_receipt"]["status"] == "sent"
    assert len(sent) == 1
    body = sent[0]["body"]
    assert body["userEmails"] == ["owner@corp.test"]
    assert f"/runs/{run_id}" in body["text"] and "Quy trình mẫu" in body["text"]
    assert sent[0]["path"].endswith("/send-message")
    assert _metric("agentos_notify_send_total", channel="fptchat", outcome="sent") == before + 1
    assert _metric("agentos_fptchat_request_seconds_count", endpoint="send-message") >= 1
    (audit,) = _audits(pg_store, run_id, "notify.send.")
    assert audit["event_type"] == "notify.send.sent"


def test_rerun_of_the_step_never_sends_twice(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store)
    _run(pg_store, run_id)
    again = _run(pg_store, run_id)
    assert again["notify_receipt"]["status"] == "already_sent"
    assert len(sent) == 1
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT status FROM notify_sends WHERE run_id=%s", (run_id,))
    assert row["status"] == "sent"


def test_a_trial_never_sends(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store)
    out = _run(pg_store, run_id, initiator="trial")
    assert out["notify_receipt"]["status"] == "dry_run"
    assert sent == []


def test_extra_recipients_without_a_guarded_approval_are_not_sent_to(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=False)
    _add_extra(pg_store, "colleague@corp.test")
    _run(pg_store, run_id)
    assert sent[0]["body"]["userEmails"] == ["owner@corp.test"]
    assert [a["event_type"] for a in _audits(pg_store, run_id, "notify.send.")] == [
        "notify.send.extras_blocked", "notify.send.sent"]


def test_extra_recipients_behind_a_guarded_approval_are_sent_to(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    _add_extra(pg_store, "Colleague@corp.test")
    _run(pg_store, run_id)
    assert sorted(sent[0]["body"]["userEmails"]) == ["colleague@corp.test", "owner@corp.test"]


def test_scheduled_run_addresses_the_workflow_owner(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store, initiator="scheduler")
    _run(pg_store, run_id)
    assert sent[0]["body"]["userEmails"] == ["owner@corp.test"]


def test_nobody_to_address_fails_the_step_loudly(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store, owner_email=None)
    with pytest.raises(ValueError, match="NOTIFY_NO_RECIPIENT"):
        _run(pg_store, run_id)
    assert sent == []


def test_a_refused_call_fails_and_the_retry_sends(pg_store, fptchat):
    sent, state = fptchat
    run_id = _seed(pg_store)
    state["status"] = 500
    before = _metric("agentos_fptchat_errors_total", code="http_500")
    with pytest.raises(RuntimeError, match="NOTIFY_SEND_FAILED"):
        _run(pg_store, run_id)
    assert _metric("agentos_fptchat_errors_total", code="http_500") == before + 1
    state["status"] = 200
    assert _run(pg_store, run_id)["notify_receipt"]["status"] == "sent"
    assert len(sent) == 2
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT status, attempts FROM notify_sends "
                                    "WHERE run_id=%s", (run_id,))
    assert (row["status"], row["attempts"]) == ("sent", 2)


def test_switched_off_channel_is_skipped_and_audited(pg_store, fptchat, monkeypatch):
    from services.notifications import service

    sent, _ = fptchat
    monkeypatch.setattr(service, "_is_enabled", lambda tenant_id=None: False)
    run_id = _seed(pg_store)
    assert _run(pg_store, run_id)["notify_receipt"]["status"] == "skipped"
    assert sent == []
    assert [a["event_type"] for a in _audits(pg_store, run_id, "notify.send.")] == [
        "notify.send.skipped"]
    # Off is a config decision, checked before the recipients: a stack without the
    # bot and without a known owner address still runs (the mcp_onboarding lane).
    no_owner = _seed(pg_store, run_id="run_t5_off", owner_email=None)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE notify_recipients SET status='removed' WHERE role='owner'")
    assert _run(pg_store, no_owner)["notify_receipt"]["status"] == "skipped"


def test_unsupported_channel_is_refused():
    from services.runtime.activities.notify_send import notify_send

    ctx = {"run_id": "r", "task_id": STEP, "initiator": OWNER, "inputs": {}}
    with pytest.raises(ValueError, match="NOTIFY_CHANNEL_UNSUPPORTED"):
        asyncio.run(notify_send(ctx, _step_config={"channel": "email"}))


# ── on_failure: report (rule 12; spec access-request-chat-self-service R-13) ──────

def _row(store, run_id: str) -> dict:
    with store._conn() as c:
        return dict(store._fetchone(c, "SELECT status, error FROM notify_sends "
                                       "WHERE run_id=%s", (run_id,)))


def _attempt(monkeypatch, attempt: int, maximum: int) -> None:
    """Run the activity as Temporal attempt ``attempt`` of a ``maximum``-attempt policy."""
    import types

    from temporalio import activity

    monkeypatch.setattr(activity, "in_activity", lambda: True)
    monkeypatch.setattr(activity, "info", lambda: types.SimpleNamespace(
        attempt=attempt, retry_policy=types.SimpleNamespace(maximum_attempts=maximum)))


def test_report_mode_turns_a_refused_last_send_into_a_failed_receipt(pg_store, fptchat,
                                                                      monkeypatch):
    """Red when rule 12 is removed (the step raises NOTIFY_SEND_FAILED and fails the run
    after the work it reports on was done) — and the report is visible: row, audit, metric."""
    sent, state = fptchat
    run_id = _seed(pg_store)
    state["status"] = 500
    _attempt(monkeypatch, 3, 3)
    before = _metric("agentos_notify_send_total", channel="fptchat", outcome="reported")
    receipt = _run(pg_store, run_id, on_failure="report")["notify_receipt"]
    assert (receipt["status"], receipt["error"]) == ("failed", "NOTIFY_SEND_FAILED")
    assert len(sent) == 1 and _row(pg_store, run_id)["status"] == "failed"
    assert _metric("agentos_notify_send_total", channel="fptchat",
                   outcome="reported") == before + 1
    (audit,) = _audits(pg_store, run_id, "notify.send.failed")
    assert audit["payload_json"]["on_failure"] == "report"


def test_report_mode_still_fails_an_attempt_a_retry_follows(pg_store, fptchat, monkeypatch):
    """Not the last attempt ⇒ the failure is not definite: the step raises, the row stays
    ``failed`` so the Temporal retry may send (rule 4 unchanged)."""
    _sent, state = fptchat
    run_id = _seed(pg_store)
    state["status"] = 500
    _attempt(monkeypatch, 1, 3)
    with pytest.raises(RuntimeError, match="NOTIFY_SEND_FAILED"):
        _run(pg_store, run_id, on_failure="report")


def test_report_mode_reports_nobody_to_address(pg_store, fptchat):
    sent, _ = fptchat
    run_id = _seed(pg_store, owner_email=None)
    receipt = _run(pg_store, run_id, on_failure="report")["notify_receipt"]
    assert (receipt["status"], receipt["error"]) == ("failed", "NOTIFY_NO_RECIPIENT")
    assert sent == [] and _row(pg_store, run_id) == {"status": "failed",
                                                     "error": "no_recipient"}


def test_report_mode_reports_a_directory_that_cannot_answer(pg_store, fptchat, monkeypatch):
    from services.runtime.activities import notify_send as ns

    def unavailable(username):
        raise ns.NotifyDirectoryUnavailable("NOTIFY_DIRECTORY_UNAVAILABLE: not set",
                                            permanent=True)

    monkeypatch.setattr(ns, "_keycloak_email", unavailable)
    run_id = _seed(pg_store, owner_email=None)
    with pytest.raises(ns.NotifyDirectoryUnavailable):  # default ``fail``: unchanged
        _run(pg_store, run_id)
    receipt = _run(pg_store, run_id, on_failure="report")["notify_receipt"]
    assert (receipt["status"], receipt["error"]) == ("failed", "NOTIFY_DIRECTORY_UNAVAILABLE")
    assert _row(pg_store, run_id) == {"status": "failed", "error": "directory_unavailable"}


def test_an_unknown_on_failure_is_refused():
    from services.runtime.activities.notify_send import notify_send

    ctx = {"run_id": "r", "task_id": STEP, "initiator": OWNER, "inputs": {}}
    with pytest.raises(ValueError, match="NOTIFY_ON_FAILURE_INVALID"):
        asyncio.run(notify_send(ctx, _step_config={"channel": "fptchat", "on_failure": "x"}))


# ── S1-I (S1-E request 1): extras are an L3 external write for the R-5 gate ──

@pytest.mark.parametrize("approval,extra,blocked", [
    (False, False, False), (False, True, True), (True, True, False)])
def test_pinning_a_version_treats_extra_recipients_as_an_l3_write(pg_store, approval,
                                                                  extra, blocked):
    """Red when ``db_notify_extra_levels`` is dropped from the version-pin gate (publish
    and the run-start snapshot both call it): a notify step that sends outside the run
    owner becomes runnable with no guarded approval upstream."""
    from services.runtime.workflow_versions.publish import PublishRefused, _assert_mcp_gate

    _seed(pg_store, approval=approval)
    if extra:
        _add_extra(pg_store, "ke.toan@corp.test")
    with pg_store._conn() as conn, conn.cursor() as cur:
        if blocked:
            with pytest.raises(PublishRefused) as excinfo:
                _assert_mcp_gate(cur, _definition(approval=approval), TENANT, WF)
            assert excinfo.value.reason == "approval_required"
        else:
            _assert_mcp_gate(cur, _definition(approval=approval), TENANT, WF)
