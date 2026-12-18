from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from services.runtime.activities import mail_flows
from tools.mcp_mock import load_fixture

SENT = datetime(2026, 12, 1, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 12, 4, tzinfo=timezone.utc)
ROW = {
    "mailbox": "mailbox-a",
    "conversation_id": "thread",
    "internet_message_id": "<original-a@example.invalid>",
    "recipients": ["to@example.invalid"],
    "sent_at": SENT,
    "expires_at": EXPIRES,
}
REPLY = {
    "id": "reply-a",
    "sender": "To@example.invalid",
    "received_at": EXPIRES.isoformat(),
    "in_reply_to": ROW["internet_message_id"],
    "reply_ref": "fixture/reply-a",
}


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"in_reply_to": "<original-b@example.invalid>"}, False),
        ({"sender": "cc@example.invalid"}, False),
        ({"received_at": "2026-12-04T00:00:01+00:00"}, False),
        ({"automatic": True}, False),
        ({"in_reply_to": None}, False),
        ({"in_reply_to": None, "references": [ROW["internet_message_id"], "<b@example.invalid>"]},
         False),
    ],
)
def test_reply_must_address_the_original_mail(overrides, expected):
    assert mail_flows._match({**REPLY, **overrides}, ROW) is expected


@pytest.mark.asyncio
async def test_tracker_scans_all_pages_and_returns_first_matching_reply(monkeypatch):
    earlier = {**REPLY, "id": "reply-earlier", "received_at": "2026-12-02T00:00:00+00:00"}
    tool = AsyncMock(side_effect=[
        {"messages": [REPLY], "cursor": "second"},
        {"messages": [earlier]},
    ])
    monkeypatch.setattr(mail_flows, "_tool", tool)
    assert await mail_flows._find_reply({}, "test", ROW) == earlier
    assert tool.await_args_list[1].args[-1]["cursor"] == "second"


@pytest.mark.asyncio
async def test_incomplete_scan_cannot_return_timeout(monkeypatch):
    tool = AsyncMock(side_effect=[{"messages": [], "cursor": "page"}, TimeoutError()])
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(TimeoutError):
        await mail_flows._find_reply({}, "test", ROW)


SENT_META = {"status": "sent", "message_id": "m", "sent_at": SENT.isoformat(),
             "mailbox": "mb", "conversation_id": "c", "internet_message_id": "<i@example.invalid>"}


@pytest.mark.parametrize("wait", [False, True])
def test_sent_dispatch_with_all_fields_passes(wait):
    mail_flows._check_sent({"wait_for_reply": wait}, SENT_META)


@pytest.mark.parametrize(("wait", "drop"), [(False, "sent_at"), (False, "message_id"),
                                            (True, "conversation_id"), (True, "mailbox")])
def test_sent_dispatch_missing_field_fails_loud_without_retry(wait, drop):
    meta = {k: v for k, v in SENT_META.items() if k != drop}
    with pytest.raises(mail_flows.ApplicationError) as err:
        mail_flows._check_sent({"wait_for_reply": wait}, meta)
    assert err.value.non_retryable and drop in str(err.value)


def test_sent_dispatch_naive_timestamp_fails_loud():
    with pytest.raises(mail_flows.ApplicationError) as err:
        mail_flows._check_sent({}, {**SENT_META, "sent_at": "2026-12-01T00:00:00"})
    assert err.value.non_retryable


def test_tool_uses_run_step_key_for_the_write_only():
    calls = []

    async def fake(ctx, **kw):
        calls.append(kw["idempotency"])
        assert kw["server"] == {"send_tracked_mail": "mail",
                                "get_mail_dispatch": "mail-dispatch"}[kw["tool"]]
        return {}

    import asyncio
    orig = mail_flows.mcp_call
    mail_flows.mcp_call = fake
    try:
        asyncio.run(mail_flows._tool({}, "t", "send_tracked_mail", {}, write=True))
        asyncio.run(mail_flows._tool({}, "t", "get_mail_dispatch", {}))
    finally:
        mail_flows.mcp_call = orig
    assert calls == ["run_step", "none"]


def test_mail_tables_have_tenant_rls():
    from services.runtime.migrations.mail_flows import DDL
    joined = "\n".join(DDL)
    for table in ("mail_sends", "mail_pending"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in joined


def test_mock_dispatch_and_tracking_tools_are_registered():
    names = {tool["name"] for tool in load_fixture("mail")["tools"]}
    assert "send_tracked_mail" in names
    assert not names & {"get_mail_dispatch", "list_mail_replies"}  # the send server only sends
    assert [tool["name"] for tool in load_fixture("mail-dispatch")["tools"]] == ["get_mail_dispatch"]
    assert all(t["effects"] == "read" for t in load_fixture("mail-dispatch")["tools"])
    assert [tool["name"] for tool in load_fixture("mail-replies")["tools"]] == ["list_mail_replies"]


# ── PG: the send claim and the tracker's failure budget ─────────────────────────────
TENANT = "fptshop"
WF = "wf_mail_send_pgtest"


#: The send step's place in wf_mail_send (#2873): after the approval, never inside it.
_GATED_DEF = {"steps": [{"id": "approve_send", "type": "approval"},
                        {"id": "send", "type": "activity", "activity": "mail_send",
                         "depends_on": ["approve_send"]}]}

def _seed_run(store, run_id="run_mail_1", *, decided_by="approver@example.invalid",
              status="approved"):
    """A run of a gated send. ``decided_by=None`` ⇒ no approval row at all."""
    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, created_at, updated_at) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
                    (WF, "Gửi mail", "platform", "published", TENANT, "owner", "owner",
                     store._json(_GATED_DEF), now, now))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                       "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id, TENANT, WF, "running", "user:owner", store._json({}), now))
        if decided_by is not None:
            store._exec(c, "INSERT INTO approvals (approval_id, run_id, step_id, status, "
                           "payload_json, decided_by, decided_at, created_at) "
                           "VALUES (?,?,?,?,?,?,?,?)",
                        (f"appr-{run_id}", run_id, "approve_send", status, store._json({}),
                         decided_by, now, now))
    return {"store": store, "run_id": run_id, "task_id": "send"}


MAIL = {"request_id": "req-1", "to": ["to@example.invalid"], "subject": "s", "body_ref": "b"}


def _fake_tool(**by_tool):
    calls = []

    async def tool(ctx, tenant, name, args, *, write=False):
        calls.append(name)
        value = by_tool[name]
        if isinstance(value, Exception):
            raise value
        return value
    return tool, calls


@pytest.mark.asyncio
async def test_send_stores_result_and_a_rerun_returns_it_without_calling(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    first = await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    again = await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert first["status"] == "sent" and again == first and calls == ["send_tracked_mail"]


@pytest.mark.asyncio
async def test_send_passes_cc_from_the_use_case(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    seen = []

    async def tool(ctx, tenant, name, args, *, write=False):
        seen.append(args)
        return SENT_META
    monkeypatch.setattr(mail_flows, "_tool", tool)
    await mail_flows.send_mail(ctx, mail={**MAIL, "cc": ["cc@example.invalid"]},
                               allowed_targets=[])
    assert seen[0]["cc"] == ["cc@example.invalid"] and set(seen[0]) >= {"to", "cc"}

@pytest.mark.parametrize("cc", ["cc@example.invalid", [""], [1]])
def test_invalid_cc_fails_loud(cc):
    with pytest.raises(mail_flows.ApplicationError, match="cc"):
        mail_flows._validate({**MAIL, "cc": cc}, [], TENANT)

@pytest.mark.asyncio
async def test_same_request_id_with_other_input_is_refused(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    tool, _ = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    with pytest.raises(mail_flows.ApplicationError, match="different input"):
        await mail_flows.send_mail(ctx, mail={**MAIL, "subject": "other"}, allowed_targets=[])


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["not_permitted", "auth"])
async def test_refused_send_records_send_failed_and_fails_the_step(pg_store, monkeypatch, reason):
    # #3019 (FADS-53496): a refused send must fail the step, never end the run «succeeded».
    ctx = _seed_run(pg_store)
    refused = mail_flows.McpCallActivityError("no", reason=reason, non_retryable=True)
    tool, calls = _fake_tool(send_tracked_mail=refused)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError) as err:
        await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert err.value.type == "MailNotSent" and err.value.non_retryable
    assert calls == ["send_tracked_mail"]
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT status FROM mail_sends WHERE request_id = ?", ("req-1",))
    assert row["status"] == "send_failed"
    with pytest.raises(mail_flows.ApplicationError, match="chưa được gửi"):  # rerun stays loud
        await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert calls == ["send_tracked_mail"]


def _age_claim(store, minutes):
    with store._conn() as c:
        store._exec(c, "UPDATE mail_sends SET claimed_at = claimed_at - make_interval(mins => ?) "
                       "WHERE tenant_id = ? AND request_id = ?", (minutes, TENANT, "req-1"))


@pytest.mark.asyncio
async def test_abandoned_claim_is_sent_by_a_rerun_once_the_server_never_saw_it(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    with pg_store._conn() as c:  # a holder that died before its call reached the mailbox
        pg_store._exec(c, "INSERT INTO mail_sends (tenant_id, request_id, input_hash, run_id, "
                          "status) VALUES (?, ?, ?, ?, 'send_unknown')",
                       (TENANT, "req-1", mail_flows.hashlib.sha256(mail_flows.json.dumps(
                           MAIL, sort_keys=True).encode()).hexdigest(), "run_other"))
    tool, calls = _fake_tool(get_mail_dispatch={"status": "not_found"}, send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError, match="đối soát"):  # claim still live
        await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert calls == ["get_mail_dispatch"]
    _age_claim(pg_store, 11)
    taken = await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert taken["status"] == "sent" and calls[-1] == "send_tracked_mail"


@pytest.mark.asyncio
async def test_own_retry_after_a_crash_sends_without_waiting_for_the_ttl(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    with pg_store._conn() as c:  # this run claimed, then its worker died before the call
        pg_store._exec(c, "INSERT INTO mail_sends (tenant_id, request_id, input_hash, run_id, "
                          "status) VALUES (?, ?, ?, ?, 'send_unknown')",
                       (TENANT, "req-1", mail_flows.hashlib.sha256(mail_flows.json.dumps(
                           MAIL, sort_keys=True).encode()).hexdigest(), "run_mail_1"))
    tool, calls = _fake_tool(get_mail_dispatch={"status": "not_found"}, send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    sent = await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert sent["status"] == "sent" and calls == ["get_mail_dispatch", "send_tracked_mail"]


@pytest.mark.asyncio
async def test_pending_dispatch_is_never_resent_even_past_the_claim_ttl(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    tool, _ = _fake_tool(send_tracked_mail=TimeoutError())
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(TimeoutError):
        await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    _age_claim(pg_store, 30)
    monkeypatch.setattr(mail_flows, "CONFIRM_DELAYS_S", (0, 0, 0))
    tool, calls = _fake_tool(get_mail_dispatch={"status": "pending"})
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError, match="đối soát"):
        await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert calls == ["get_mail_dispatch"] * 4  # first read + 3 bounded re-reads, no send


def _sequence_tool(**by_tool):
    """Like ``_fake_tool`` but each tool answers its list in order (last one repeats)."""
    calls = []

    async def tool(ctx, tenant, name, args, *, write=False):
        calls.append(name)
        answers = by_tool[name]
        return answers[min(calls.count(name), len(answers)) - 1]
    return tool, calls


@pytest.mark.asyncio
async def test_pending_after_send_is_confirmed_then_tracked(pg_store, monkeypatch):
    # #3035 (FADS-53496): the server answers «pending» right after a send. The step must
    # re-read the dispatch until «sent», then record it and start waiting for the reply.
    ctx = _seed_run(pg_store)
    monkeypatch.setattr(mail_flows, "CONFIRM_DELAYS_S", (0, 0, 0))
    pending = {"status": "pending", "message_id": "m", "mailbox": "mb", "conversation_id": "c"}
    tool, calls = _sequence_tool(send_tracked_mail=[pending],
                                 get_mail_dispatch=[pending, SENT_META])
    monkeypatch.setattr(mail_flows, "_tool", tool)
    result = await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert result["status"] == "sent" and result["message_id"] == "m"
    assert calls == ["send_tracked_mail", "get_mail_dispatch", "get_mail_dispatch"]
    assert calls.count("send_tracked_mail") == 1  # the confirm loop never sends
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT status FROM mail_sends WHERE request_id = ?",
                                 ("req-1",))
    assert row["status"] == "sent"


@pytest.mark.asyncio
async def test_pending_that_turns_failed_is_send_failed(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    monkeypatch.setattr(mail_flows, "CONFIRM_DELAYS_S", (0,))
    tool, calls = _sequence_tool(send_tracked_mail=[{"status": "pending"}],
                                 get_mail_dispatch=[{"status": "failed"}])
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError, match="chưa được gửi"):
        await mail_flows.send_mail(ctx, mail=MAIL, allowed_targets=[])
    assert calls == ["send_tracked_mail", "get_mail_dispatch"]


@pytest.mark.asyncio
async def test_a_reply_scan_that_keeps_failing_hands_off_tracking_failed(pg_store, monkeypatch):
    ctx = _seed_run(pg_store)
    wait = {**MAIL, "wait_for_reply": True, "reply_timeout_seconds": 86400,
            "result_target": "wf_mail_test_result", "correlation_id": "case-1"}
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO mail_sends (tenant_id, request_id, input_hash, run_id, "
                          "status) VALUES (?, ?, 'h', ?, 'waiting_for_reply')",
                       (TENANT, "req-1", "run_mail_1"))
    meta = {**SENT_META, "sent_at": datetime.now(timezone.utc).isoformat()}
    mail_flows._record_result(pg_store, (TENANT, "req-1"), wait, meta)
    tool, _ = _fake_tool(list_mail_replies=TimeoutError())
    monkeypatch.setattr(mail_flows, "_tool", tool)
    delivered = []

    async def deliver(store, row, targets):
        delivered.append(row["result"])
    monkeypatch.setattr(mail_flows, "_deliver", deliver)
    for _ in range(mail_flows.MAX_SCAN_FAILURES):
        with pg_store._conn() as c:
            pg_store._exec(c, "UPDATE mail_pending SET next_scan_at = now() - interval '1 minute'")
        await mail_flows.track_replies(ctx, allowed_targets=["wf_mail_test_result"])
    assert delivered == []
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE mail_pending SET next_scan_at = now() - interval '1 minute'")
    out = await mail_flows.track_replies(ctx, allowed_targets=["wf_mail_test_result"])
    assert out["delivered"] == 1 and delivered[0]["status"] == "tracking_failed"


def test_mail_migration_runs_twice(pg_store):
    from services.runtime.migrations.mail_flows import DDL
    for _ in range(2):
        with pg_store._conn() as c:
            for sql in DDL:
                pg_store._exec(c, sql)


# ── #2827: request_id from the handoff stamp when the use case leaves it out ────────

def _seed_handed_run(store, run_id, *, step_id="s_mail", item_key="TCK-1",
                     from_workflow="wf_uc_parent"):
    ctx = _seed_run(store, run_id)
    stamp = {"parent_run_id": "run_parent", "step_id": step_id,
             "from_workflow": from_workflow, "item_key": item_key}
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET inputs_json = ? WHERE run_id = ?",
                    (store._json({"_handoff": stamp}), run_id))
    return ctx

MAIL_NO_KEY = {k: v for k, v in MAIL.items() if k != "request_id"}

@pytest.mark.asyncio
async def test_missing_request_id_takes_the_handoff_key_and_a_rerun_does_not_resend(
        pg_store, monkeypatch):
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    first = await mail_flows.send_mail(_seed_handed_run(pg_store, "run_a"),
                                       mail=MAIL_NO_KEY, allowed_targets=[])
    # A NEW mail run for the same item (the handoff re-ran after a failure).
    again = await mail_flows.send_mail(_seed_handed_run(pg_store, "run_b"),
                                       mail=MAIL_NO_KEY, allowed_targets=[])
    assert first["request_id"] == "handoff:wf_uc_parent:s_mail:TCK-1"
    assert again == first and calls == ["send_tracked_mail"]

@pytest.mark.asyncio
async def test_two_steps_of_one_item_get_two_keys(pg_store, monkeypatch):
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    a = await mail_flows.send_mail(_seed_handed_run(pg_store, "run_a", step_id="s_confirm"),
                                   mail=MAIL_NO_KEY, allowed_targets=[])
    b = await mail_flows.send_mail(_seed_handed_run(pg_store, "run_b", step_id="s_remind"),
                                   mail=MAIL_NO_KEY, allowed_targets=[])
    assert a["request_id"] != b["request_id"] and len(calls) == 2

@pytest.mark.asyncio
@pytest.mark.parametrize("item_key", ["", "   "])
async def test_missing_request_id_without_item_key_fails_before_the_tool(
        pg_store, monkeypatch, item_key):
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError, match="request_id missing"):
        await mail_flows.send_mail(_seed_handed_run(pg_store, "run_a", item_key=item_key),
                                   mail=MAIL_NO_KEY, allowed_targets=[])
    assert calls == []

@pytest.mark.asyncio
async def test_missing_request_id_on_a_run_not_handed_off_fails(pg_store, monkeypatch):
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError, match="request_id missing"):
        await mail_flows.send_mail(_seed_run(pg_store), mail=MAIL_NO_KEY, allowed_targets=[])
    assert calls == []

@pytest.mark.asyncio
async def test_a_request_id_from_the_use_case_wins_over_the_handoff_key(pg_store, monkeypatch):
    tool, _ = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    out = await mail_flows.send_mail(_seed_handed_run(pg_store, "run_a"),
                                     mail=MAIL, allowed_targets=[])
    assert out["request_id"] == "req-1"

@pytest.mark.parametrize("bad", ["", "  ", 7])
def test_an_empty_or_non_text_request_id_is_refused(bad):
    with pytest.raises(mail_flows.ApplicationError, match="request_id"):
        mail_flows._with_request_id({**MAIL, "request_id": bad}, None)

# ── ams-w7 R-1/R-2/R-6: caller's approver + summary on the ONE send approval ──────────
import json as _json  # noqa: E402
from pathlib import Path as _Path  # noqa: E402

from services.runtime.approval_assignee import ASSIGNEE_KEY, with_assignee  # noqa: E402
from services.runtime.tools.option_exclusions import card_text  # noqa: E402
from services.runtime.workflow_resolve import _resolve  # noqa: E402

_PACK = _json.loads((_Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed"
                     / "packs" / "mail-worker.json").read_text(encoding="utf-8"))
_DEFS = {w["id"]: w["definition"] for w in _PACK["workflows"]}
_APPROVE = _DEFS["wf_mail_send"]["steps"][0]
_SEND = _DEFS["wf_mail_send"]["steps"][1]
W7_RESULT = "wf_ams_sr_data_export_mail_result"
FULL = {**MAIL, "cc": ["cc@example.invalid"], "attachments": ["minio://t/a.xlsx"],
        "approver": "monitor.a", "approval_summary": "Ticket SR-1: xuất dữ liệu."}

def _card(mail):
    vars_ = {"mail": mail}
    return with_assignee(card_text(_APPROVE, vars_, _DEFS["wf_mail_send"], _resolve),
                         _APPROVE, vars_, _resolve)

def test_caller_approver_gets_the_one_send_approval_with_a_full_summary():
    card = _card(FULL)
    assert card[ASSIGNEE_KEY] == {"expr": "${mail.approver?}", "value": "monitor.a"}
    for part in ("to@example.invalid", "cc@example.invalid", "s", "minio://t/a.xlsx",
                 "Ticket SR-1: xuất dữ liệu."):
        assert part in card["summary"]

@pytest.mark.parametrize("approver", [None, "", "  "])
def test_no_approver_keeps_the_role_inbox(approver):
    mail = {**MAIL, "approver": approver} if approver is not None else MAIL
    card = _card(mail)
    assert ASSIGNEE_KEY not in card and "${" not in card["summary"]
    assert _APPROVE["approver_role"] == "ams.approver"

@pytest.mark.asyncio
async def test_approval_keys_are_not_forwarded_to_the_mail_server(pg_store, monkeypatch):
    seen = []

    async def tool(ctx, tenant, name, args, *, write=False):
        seen.append(args)
        return SENT_META
    monkeypatch.setattr(mail_flows, "_tool", tool)
    await mail_flows.send_mail(_seed_run(pg_store), mail=FULL, allowed_targets=[])
    assert not {"approver", "approval_summary", "request_id"} & set(seen[0])

@pytest.mark.parametrize("key", ["approver", "approval_summary"])
def test_non_text_approval_key_fails_loud(key):
    with pytest.raises(mail_flows.ApplicationError, match=key):
        mail_flows._validate({**MAIL, key: ["x"]}, [], TENANT)

@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [{"status": "rejected"}, {"decided_by": None},
                                  {"decided_by": "system:policy"}])
async def test_rejected_missing_or_system_approval_never_sends(pg_store, monkeypatch, seed):
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(mail_flows.ApplicationError, match="approval"):
        await mail_flows.send_mail(_seed_run(pg_store, **seed), mail=FULL, allowed_targets=[])
    assert calls == []

@pytest.mark.asyncio
async def test_auto_approved_gate_never_sends(pg_store, monkeypatch):
    """An auto-approve rule is no person confirming THIS send (approver_sso refuses it too)."""
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    ctx = _seed_run(pg_store, decided_by="system:auto")
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE approvals SET payload_json = ? WHERE run_id = ?",
                       (pg_store._json({"on_behalf_of": "owner@example.invalid"}), ctx["run_id"]))
    with pytest.raises(mail_flows.ApplicationError, match="approval"):
        await mail_flows.send_mail(ctx, mail=FULL, allowed_targets=[])
    assert calls == []

@pytest.mark.asyncio
async def test_a_send_step_with_no_approval_before_it_never_sends(pg_store, monkeypatch):
    """The send inside the approval (the old on_approve shape) has no gate ancestor."""
    tool, calls = _fake_tool(send_tracked_mail=SENT_META)
    monkeypatch.setattr(mail_flows, "_tool", tool)
    ctx = {**_seed_run(pg_store), "task_id": "approve_send"}
    with pytest.raises(mail_flows.ApplicationError, match="approval"):
        await mail_flows.send_mail(ctx, mail=FULL, allowed_targets=[])
    assert calls == []

def test_w7_result_flow_is_an_allowed_target_of_send_and_track():
    send = _SEND["inputs"]["allowed_targets"]
    track = _DEFS["wf_mail_track_replies"]["steps"][0]["inputs"]["allowed_targets"]
    for targets in (send, track):
        assert targets == ["wf_mail_test_result", W7_RESULT]
    # Canonical id listed; the handoff check also accepts the tenant instance id.
    from services.runtime.activities.handoff import allowed_target
    assert allowed_target({"allowed_targets": send}, W7_RESULT, TENANT) == W7_RESULT


def test_send_runs_after_the_approval_as_the_approver():
    """#2873: a write tool never runs as the platform. The send is its own step behind the
    approval, and the send server takes the approver's SSO token."""
    assert "on_approve" not in _APPROVE
    assert _SEND["activity"] == "mail_send" and _SEND["depends_on"] == ["approve_send"]
    assert _DEFS["wf_mail_send"]["result_steps"] == ["send"]
    strategies = {s["server_key"]: s["token_strategy"] for s in _PACK["mcp_servers"]}
    assert strategies == {"mail": "approver_sso", "mail-dispatch": "client_credentials",
                          "mail-replies": "client_credentials"}


def test_the_platform_identity_refuses_the_send_tool():
    """Why the send server is approver_sso: the service-identity gate refuses a write first,
    with no grant or DB row able to open it."""
    from services.runtime.tools.service_grants import (
        ServiceGrantDenied, assert_service_identity_allowed)
    with pytest.raises(ServiceGrantDenied) as err:
        assert_service_identity_allowed(None, tenant_id=TENANT, worker_id="w",
                                        server_key="mail", tool_name="send_tracked_mail",
                                        effects="write")
    assert err.value.reason == "write_tool_requires_user_token"


# ── #3047 (AD-46): the result hands off the replier and the sent subject ────────────
async def _track_one(pg_store, monkeypatch, replies):
    ctx = _seed_run(pg_store)
    wait = {**MAIL, "subject": "Xin duyệt xuất dữ liệu", "wait_for_reply": True,
            "reply_timeout_seconds": 86400, "result_target": "wf_mail_test_result",
            "correlation_id": "case-1"}
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO mail_sends (tenant_id, request_id, input_hash, run_id, "
                          "status) VALUES (?, ?, 'h', ?, 'waiting_for_reply')",
                       (TENANT, "req-1", "run_mail_1"))
    mail_flows._record_result(pg_store, (TENANT, "req-1"), wait, SENT_META)
    tool, _ = _fake_tool(list_mail_replies={"messages": replies})
    monkeypatch.setattr(mail_flows, "_tool", tool)
    delivered = []

    async def deliver(store, row, targets):
        delivered.append(row["result"])
    monkeypatch.setattr(mail_flows, "_deliver", deliver)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE mail_pending SET next_scan_at = now() - interval '1 minute', "
                          "expires_at = now() - interval '1 second'")
    await mail_flows.track_replies(ctx, allowed_targets=["wf_mail_test_result"])
    return delivered


@pytest.mark.asyncio
async def test_replied_result_carries_reply_sender_and_sent_subject(pg_store, monkeypatch):
    reply = {**REPLY, "in_reply_to": SENT_META["internet_message_id"],
             "received_at": "2026-12-02T00:00:00+00:00"}
    monkeypatch.setattr(mail_flows, "_match", lambda r, row: True)
    out = await _track_one(pg_store, monkeypatch, [reply])
    assert out[0]["status"] == "replied"
    assert out[0]["reply_sender"] == "To@example.invalid"
    assert out[0]["subject"] == "Xin duyệt xuất dữ liệu"


@pytest.mark.asyncio
async def test_timeout_result_has_subject_but_no_reply_sender(pg_store, monkeypatch):
    out = await _track_one(pg_store, monkeypatch, [])
    assert out[0]["status"] == "timeout" and "reply_sender" not in out[0]
    assert out[0]["subject"] == "Xin duyệt xuất dữ liệu"


def test_result_flows_declare_reply_sender_and_subject_inputs():
    for wf in ("wf_mail_test_result",):
        names = {i["name"] if isinstance(i, dict) else i
                 for i in _DEFS[wf].get("inputs", [])}
        assert {"reply_sender", "subject"} <= names, wf
