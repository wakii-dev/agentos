"""approvals-rejected-block-failed-runs T-2 (R-3) — a system fault of a run holds every
outbound write and every handoff after it; a business answer does not.

Pure part: the classification table, pinned to the codes / reasons the MCP hub can set
(``workflow_step_policy.MCP_CALL_CODES`` / ``MCP_CALL_REASONS``), so a value the hub adds cannot
reach the table unclassified.

PG part (run via ``scripts/test-eks.sh``): the ledger ``tool_invocations`` is the source —
``mcp_call`` records ``error_code`` / ``degraded`` itself, then the two doors read it back
(``mcp_call`` write door, ``start_handoff`` for the Temporal activity AND the dev ``Executor``).
The INC-03.1 / ``TADS-67321`` case (step ``s03a_get_order_history`` of ``wf_ams_inc_03_1``,
``lc-rsa-order-read.getOrderHistory`` answering with a ``shipment`` that breaks the output
schema, ``reason=schema``, ``for_each`` item ``s03a_get_order_history[0]``) is built from the
shape of the pack, not copied from the DB.

Red when reverted (each group on its own):
  * drop ``hold_write_after_fault`` from ``activities/mcp_call`` → ``test_*_write_is_held_*``,
    ``test_the_ledger_records_the_code_*`` (chain) fail;
  * drop ``_hold_system_fault`` from ``start_handoff`` → ``test_a_handoff_after_a_system_fault_*``
    and ``test_the_dev_executor_*`` fail;
  * ``classify`` ignoring ``code`` → ``test_code_is_read_before_reason`` fails;
  * ``_finish`` not writing ``error_code`` / ``degraded`` → the chain tests fail (the door sees
    nothing / counts a degraded read);
  * dropping the ``own_step`` exclusion → ``test_a_steps_own_failed_attempt_does_not_hold_it``;
  * dropping ``final_only`` from ``assert_no_system_fault`` / ``pending`` from ``mcp_call._finish``
    → ``test_a_read_attempt_temporal_still_repeats_*``, ``test_the_activity_leaves_a_repeated_*``
    (review P1-1 a);
  * dropping the ``key`` reuse check from ``hold_write_after_fault`` →
    ``test_a_write_that_already_succeeded_is_reused_not_held`` (review P1-1 b).
"""
from __future__ import annotations

import asyncio
import itertools
import json
import uuid

import pytest

from services.runtime import run_faults as rf
from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import http_gateway, mcp_client_hub, mcp_policy
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.workflow_step_policy import MCP_CALL_CODES, MCP_CALL_REASONS

TENANT = "fptshop"
ACTOR = "sub-actor-rf"
WORKER = "wk_rf"
RUN = "run_rf_1"
_TICK = itertools.count()


# ── the table ────────────────────────────────────────────────────────────────

def test_every_hub_reason_and_code_is_classified_explicitly():
    """No value of the hub falls through to the fail-closed default by accident."""
    codes = [rf.BUSINESS_CODES, rf.SYSTEM_CODES, rf.PERSON_CODES]
    reasons = [rf.BUSINESS_REASONS, rf.SYSTEM_REASONS, rf.PERSON_REASONS]
    assert set(MCP_CALL_CODES) == set().union(*codes)
    assert set(MCP_CALL_REASONS) == set().union(*reasons)
    assert sum(len(s) for s in codes) == len(set().union(*codes))      # each in ONE class
    assert sum(len(s) for s in reasons) == len(set().union(*reasons))


@pytest.mark.parametrize("reason,code,kind", [
    ("not_permitted", "", rf.BUSINESS),
    ("http", "not_found", rf.BUSINESS),
    ("schema", "invalid_arguments", rf.BUSINESS),     # bad ticket data (OQ-2), not a tool fault
    ("http", "conflict", rf.BUSINESS),
    ("http", "upstream_forbidden", rf.BUSINESS),
    ("http", "forbidden", rf.BUSINESS),
    ("schema", "", rf.SYSTEM),                        # the INC-03.1 case
    ("timeout", "", rf.SYSTEM),
    ("http", "", rf.SYSTEM),
    ("ssrf", "", rf.SYSTEM),
    ("policy", "", rf.SYSTEM),
    ("http", "upstream_unavailable", rf.SYSTEM),
    ("http", "upstream_timeout", rf.SYSTEM),
    ("http", "upstream_bad_response", rf.SYSTEM),
    ("http", "upstream_rate_limited", rf.SYSTEM),
    ("http", "internal", rf.SYSTEM),
    ("http", "egress_blocked", rf.SYSTEM),
    ("outcome_unknown", "outcome_unknown", rf.SYSTEM),
    ("auth", "", rf.NEEDS_PERSON),
    ("sso_required", "", rf.NEEDS_PERSON),
    ("sso_relogin", "", rf.NEEDS_PERSON),
    ("http", "pat_missing", rf.NEEDS_PERSON),
    ("http", "session_expired", rf.NEEDS_PERSON),
    ("http", "unauthenticated", rf.NEEDS_PERSON),
    ("http", "upstream_unauthorized", rf.NEEDS_PERSON),
])
def test_classification_table(reason, code, kind):
    assert rf.classify(reason, code) == kind


def test_code_is_read_before_reason():
    """``reason=schema`` is a tool fault, but the same reason with the tool's own
    ``invalid_arguments`` is the ticket's data; ``reason=auth`` with a business code too."""
    assert rf.classify("schema", "") == rf.SYSTEM
    assert rf.classify("schema", "invalid_arguments") == rf.BUSINESS
    assert rf.classify("auth", "upstream_forbidden") == rf.BUSINESS


@pytest.mark.parametrize("reason,code", [("new_reason", ""), ("", ""), ("http", "new_code"),
                                         (None, None)])
def test_a_value_outside_the_table_is_a_system_fault(reason, code):
    assert rf.classify(reason, code) == rf.SYSTEM     # fail-closed: hold rather than comment


@pytest.mark.parametrize("reason,code,hint", [
    ("http", "pat_missing", "pat"), ("http", "upstream_unauthorized", "pat"),
    ("http", "unauthenticated", "pat"), ("auth", "", "pat"),
    ("sso_required", "", "sso"), ("sso_relogin", "", "sso"), ("auth", "session_expired", "sso"),
    ("schema", "", None), ("timeout", "upstream_timeout", None), ("http", "not_found", None)])
def test_hint_code_only_for_a_fault_a_person_must_fix(reason, code, hint):
    kind = rf.classify(reason, code)
    fault = rf.Fault("s", "jira", "t", reason, code, kind, None, None)
    assert fault.hint_code == hint


def test_the_held_code_is_non_retryable_in_the_workflow_sandbox_list():
    from services.runtime.triggers.workflows import NON_RETRYABLE

    assert rf.HELD_CODE in NON_RETRYABLE


def test_a_fault_step_drops_the_for_each_item_suffix():
    fault = rf.Fault("s03a_get_order_history[2]", "s", "t", "schema", "", rf.SYSTEM, None, None)
    assert fault.step == "s03a_get_order_history"
    assert fault.as_dict()["step"] == "s03a_get_order_history[2]"   # the detail keeps the item


# ── review P1-1 a: is this failed attempt final? ─────────────────────────────

def _err(reason="http", code="upstream_timeout", **kw):
    exc = mcp_client_hub.McpCallError("x", reason=reason, code=code)
    for k, v in kw.items():
        setattr(exc, k, v)
    return exc


@pytest.mark.parametrize("exc,external,pending", [
    (_err(), False, True),                                   # transient system fault, retried
    (_err("timeout", ""), False, True),
    (_err(), True, False),                                   # external zone: never re-run (T-12)
    (_err("schema", ""), False, False),                      # a repeat cannot cure it
    (_err("schema", "invalid_arguments"), False, False),     # call_is_final
    (_err("http", "pat_missing"), False, False),             # a person must act first
    (_err("http", "outcome_unknown"), False, False),         # the write is burnt
    (_err(final=True), False, False),                        # refused personal PAT (R-11 b)
])
def test_retry_pending_only_for_a_transient_fault_temporal_repeats(monkeypatch, exc, external,
                                                                   pending):
    monkeypatch.setattr(rf, "_attempt_left", lambda: True)
    assert rf.retry_pending(exc, external) is pending


def test_no_attempt_left_means_final(monkeypatch):
    monkeypatch.setattr(rf, "_attempt_left", lambda: False)
    assert rf.retry_pending(_err(), False) is False


def test_attempt_left_reads_the_activitys_own_retry_policy(monkeypatch):
    from types import SimpleNamespace

    from temporalio import activity

    assert rf._attempt_left() is False                      # outside Temporal: one try
    for attempt, maximum, left in ((1, 3, True), (3, 3, False), (7, 0, True), (2, 2, False)):
        info = SimpleNamespace(attempt=attempt,
                               retry_policy=SimpleNamespace(maximum_attempts=maximum))
        monkeypatch.setattr(activity, "info", lambda info=info: info)
        assert rf._attempt_left() is left, (attempt, maximum)
    monkeypatch.setattr(activity, "info", lambda: SimpleNamespace(attempt=3, retry_policy=None))
    assert rf._attempt_left() is False                      # no policy reported: MCP default (3)


# ── pure: fault clearance by a later succeeded OR business answer ──────────────

def _ts(seconds: int):
    from datetime import datetime, timedelta, timezone

    return datetime(2026, 11, 30, 16, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=seconds)


def _mem_row(step_id, *, status="failed", reason="auth", code="session_expired",
             server="lc-rsa-order-read", tool="getOrderHistory",
             started=0, finished=0, degraded=False):
    return {
        "step_id": step_id, "server_key": server, "tool_name": tool, "status": status,
        "error_reason": reason if status == "failed" else None,
        "error_code": code if status == "failed" else None,
        "identity_sub": None, "degraded": degraded,
        "started_at": _ts(started),
        "finished_at": None if finished is None else _ts(finished),
    }


class _MemStore:
    def __init__(self, rows):
        self._rows = rows

    def _fetchall(self, conn, sql, params):
        return list(self._rows)


@pytest.mark.parametrize("reason,code", [
    ("not_permitted", None),                                 # CI TADS-67881 run_308cb97bf6c94102
    ("http", "not_found"),
    ("http", "upstream_forbidden"),
    ("http", "forbidden"),
    ("schema", "invalid_arguments"),
    ("http", "conflict"),
])
def test_a_later_business_answer_clears_an_earlier_session_expired_fault(reason, code):
    """After awaiting_login re-login, RSA returning 403/404 (BUSINESS) proves the session
    worked and must clear the stale session_expired attempt of the same step/tool."""
    rows = [
        _mem_row("s01a_get_order_history[0]", reason="auth", code="session_expired",
                 started=-60, finished=-60),
        _mem_row("s01a_get_order_history[0]", reason=reason, code=code,
                 started=240, finished=240),
    ]
    assert rf.system_faults(_MemStore(rows), None, RUN, tenant_id=TENANT, final_only=True) == []
    assert rf.system_faults(_MemStore(rows), None, RUN, tenant_id=TENANT) == []


def test_a_pending_failed_row_is_cleared_by_a_later_business_answer():
    rows = [
        _mem_row("s01a[0]", reason="auth", code="session_expired", started=-30, finished=None),
        _mem_row("s01a[0]", reason="not_permitted", code=None, started=-10, finished=-5),
    ]
    assert rf.system_faults(_MemStore(rows), None, RUN, tenant_id=TENANT) == []


def test_business_clearance_guards_do_not_widen():
    # 1. non-business code overrides reason=not_permitted (classify == NEEDS_PERSON)
    rows_code_wins = [
        _mem_row("s01a[0]", reason="auth", code="session_expired", started=-30, finished=-30),
        _mem_row("s01a[0]", reason="not_permitted", code="session_expired",
                 started=-10, finished=-10),
    ]
    assert len(rf._select_faults(rows_code_wins, final_only=True)) == 2

    # 2. older business answer does not clear a newer session_expired
    rows_older = [
        _mem_row("s01a[0]", reason="not_permitted", code=None, started=-30, finished=-30),
        _mem_row("s01a[0]", reason="auth", code="session_expired", started=-10, finished=-10),
    ]
    assert [f.code for f in rf._select_faults(rows_older, final_only=True)] == ["session_expired"]

    # 3. unfinished business row (finished_at=None) does not clear
    rows_open = [
        _mem_row("s01a[0]", reason="auth", code="session_expired", started=-30, finished=-30),
        _mem_row("s01a[0]", reason="not_permitted", code=None, started=-10, finished=None),
    ]
    assert [f.code for f in rf._select_faults(rows_open, final_only=True)] == ["session_expired"]

    # 4. sibling for_each item or other tool/server does not clear
    rows_sibling = [
        _mem_row("s01a[0]", reason="auth", code="session_expired", started=-30, finished=-30),
        _mem_row("s01a[1]", reason="not_permitted", code=None, started=-10, finished=-10),
        _mem_row("s01a[0]", tool="other", reason="not_permitted", code=None,
                 started=-10, finished=-10),
        _mem_row("s01a[0]", server="other", reason="not_permitted", code=None,
                 started=-10, finished=-10),
    ]
    assert [f.step_id for f in rf._select_faults(rows_sibling, final_only=True)] == ["s01a[0]"]

    # 5. NULL step_id is never cleared by another NULL step_id row
    rows_null = [
        _mem_row(None, reason="auth", code="session_expired", started=-30, finished=-30),
        _mem_row(None, reason="not_permitted", code=None, started=-10, finished=-10),
    ]
    assert [f.step_id for f in rf._select_faults(rows_null, exclude_step="zzz")] == [""]

    # 6. degraded system fault does not clear an earlier non-degraded fault
    rows_degraded = [
        _mem_row("s01a[0]", reason="auth", code="session_expired", started=-30, finished=-30),
        _mem_row("s01a[0]", reason="http", code="upstream_timeout", started=-10, finished=-10,
                 degraded=True),
    ]
    assert [f.code for f in rf._select_faults(rows_degraded, final_only=True)] == [
        "session_expired"]


# ── PG: the ledger source ────────────────────────────────────────────────────

def _ledger(store, run_id, step_id, *, status="failed", reason="schema", code=None,
            degraded=False, server="lc-rsa-order-read", tool="getOrderHistory", sub=None,
            tenant=TENANT, pending=False):
    """One ``tool_invocations`` row the way ``mcp_call._finish`` leaves it (``pending``: an
    attempt Temporal still repeats — no ``finished_at``)."""
    done = "NULL" if pending else "NOW() + make_interval(secs => ?)"
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
               "server_key, tool_name, status, error_reason, error_code, degraded, "
               f"identity_sub, request_redacted, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?, "
               f"{done})",
            (f"k-{uuid.uuid4().hex}", tenant, run_id, step_id, server, tool, status,
             reason if status == "failed" else None, code, degraded, sub, store._json({}),
             *(() if pending else (float(next(_TICK)),))))


def _faults(store, run_id=RUN, **kw):
    with store._conn() as c:
        return rf.system_faults(store, c, run_id, tenant_id=TENANT, **kw)


def test_the_ledger_yields_system_faults_only_oldest_first(pg_store):
    _ledger(pg_store, RUN, "s03a[0]", reason="schema")
    _ledger(pg_store, RUN, "s03b", reason="http", code="not_found")        # business answer
    _ledger(pg_store, RUN, "s03c", reason="timeout", degraded=True)        # declared degrade
    _ledger(pg_store, RUN, "s03d", status="succeeded")                      # fine
    _ledger(pg_store, "run_other", "x", reason="schema")                    # another run
    _ledger(pg_store, RUN, "s03e", reason="auth", code="pat_missing", sub="u.monitor",
            server="jira")
    _ledger(pg_store, RUN, "s03f", reason="schema", tenant="longchau")      # another tenant
    got = _faults(pg_store)
    assert [(f.step_id, f.kind) for f in got] == [("s03a[0]", rf.SYSTEM),
                                                  ("s03e", rf.NEEDS_PERSON)]
    assert (got[1].server, got[1].identity_sub, got[1].hint_code) == ("jira", "u.monitor", "pat")
    assert _faults(pg_store, None) == []
    assert [f.step_id for f in _faults(pg_store, exclude_step="s03a[0]")] == ["s03e"]


def test_assert_no_system_fault_refuses_with_the_callers_error_and_counts(pg_store):
    _ledger(pg_store, RUN, "s03a[0]", reason="schema")
    before = rf.HELD.labels("handoff")._value.get()
    with pg_store._conn() as c, pytest.raises(ValueError) as err:
        rf.assert_no_system_fault(pg_store, c, RUN, tenant_id=TENANT, door="handoff",
                                  refuse=ValueError)
    assert rf.HELD_CODE in str(err.value) and "s03a" in str(err.value)
    assert "schema" in str(err.value)
    assert rf.HELD.labels("handoff")._value.get() == before + 1
    with pg_store._conn() as c:                          # a clean run passes, nothing counted
        rf.assert_no_system_fault(pg_store, c, "run_clean", tenant_id=TENANT, door="handoff",
                                  refuse=ValueError)
    assert rf.HELD.labels("handoff")._value.get() == before + 1


# ── PG: the mcp_call door (INC-03.1 → no comment) ────────────────────────────

IN_SCHEMA = ('{"type":"object","required":["requester"],'
             '"properties":{"requester":{"type":"string"},"note":{"type":"string"}}}')
OUT_SCHEMA = ('{"type":"object","required":["ticket_id"],'
              '"properties":{"ticket_id":{"type":"string"}}}')


@pytest.fixture
def hub(pg_store):
    """One WRITE tool (``ssc.ticket_create``) + one READ tool (``ssc.ticket_get``)."""
    with pg_store._conn() as conn:
        apply_to(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                " token_strategy, delegation_level, timeout_s) "
                "VALUES ('mcps_1', %s, 'ssc', 'http://ssc.svc.cluster.local:8000', "
                " 'user', 'L3', 30)", (TENANT,))
            for tid, tool, effects in (("mcpt_w", "ticket_create", "write"),
                                       ("mcpt_r", "ticket_get", "read")):
                cur.execute(
                    "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                    " input_schema, output_schema, effects, delegation_level, idempotency) "
                    "VALUES (%s, %s, 'ssc', %s, %s::jsonb, %s::jsonb, %s, 'L3', 'run_step')",
                    (tid, TENANT, tool, IN_SCHEMA, OUT_SCHEMA, effects))
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_store


@pytest.fixture
def wire(monkeypatch):
    calls: list[str] = []

    async def _fake(client, method, url, **kwargs):
        calls.append(url)
        return HttpFetchResult(status_code=200, body=b'{"ticket_id": "SSC-123"}')

    monkeypatch.setattr(http_gateway, "fetch", _fake)
    return calls


async def _call(store, *, step_id, tool="ticket_create", **extra):
    ctx = {"store": store, "run_id": RUN, "initiator": "finance.lead",
           "vars": {"chain": TENANT}, "principal_token": "usertok"}
    return await mcp_call_mod.mcp_call(
        ctx, run_id=RUN, step_id=step_id, server="ssc", tool=tool,
        arguments={"requester": "finance.lead"}, idempotency="run_step", **extra)


def _ledger_steps(store):
    with store._conn() as c:
        return {r["step_id"]: dict(r) for r in store._fetchall(
            c, "SELECT step_id, status, error_reason, error_code, degraded "
               "FROM tool_invocations WHERE run_id = %s", (RUN,))}


@pytest.mark.asyncio
async def test_a_write_is_held_after_the_inc03_1_lookup_fault(hub, wire):
    """``s03a_get_order_history[0]`` failed ``schema`` (a ``for_each`` item that continued);
    the conclusion write that follows never leaves."""
    _ledger(hub, RUN, "s03a_get_order_history[0]", reason="schema")
    before = rf.HELD.labels("mcp_write")._value.get()
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _call(hub, step_id="s05_jira_add_comment")
    assert err.value.reason == "policy" and err.value.non_retryable is True
    assert rf.HELD_CODE in str(err.value) and "s03a_get_order_history" in str(err.value)
    assert wire == []                                            # nothing left the platform
    assert "s05_jira_add_comment" not in _ledger_steps(hub)      # no claim, no ledger row
    assert rf.HELD.labels("mcp_write")._value.get() == before + 1


@pytest.mark.asyncio
async def test_a_write_is_held_after_a_fault_a_person_must_fix(hub, wire):
    _ledger(hub, RUN, "s_read", reason="auth", code="pat_missing", server="jira")
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _call(hub, step_id="s_write")
    assert wire == []


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [
    {"reason": "http", "code": "upstream_forbidden"},     # the source said no (order_unviewable)
    {"reason": "http", "code": "not_found"},
    {"reason": "schema", "code": "invalid_arguments"},
    {"reason": "not_permitted", "code": None},
    {"reason": "timeout", "code": None, "degraded": True},  # the read declared degrade (OQ-3)
])
async def test_a_business_answer_or_a_declared_degrade_does_not_hold_the_write(hub, wire, fault):
    _ledger(hub, RUN, "s_read", **fault)
    result = await _call(hub, step_id="s_write")
    assert result["ticket_id"] == "SSC-123" and len(wire) == 1


@pytest.mark.asyncio
async def test_a_read_still_runs_after_a_system_fault(hub, wire):
    _ledger(hub, RUN, "s_read_a", reason="timeout")
    result = await _call(hub, step_id="s_read_b", tool="ticket_get", compiled_effects="read")
    assert result["ticket_id"] == "SSC-123" and len(wire) == 1


@pytest.mark.asyncio
async def test_a_steps_own_failed_attempt_does_not_hold_it(hub, wire):
    """A transient write failure keeps its Temporal retry: only OTHER steps' faults hold."""
    _ledger(hub, RUN, "s_write", reason="http", code="upstream_unavailable")
    result = await _call(hub, step_id="s_write")
    assert result["ticket_id"] == "SSC-123" and len(wire) == 1


@pytest.mark.asyncio
async def test_the_ledger_records_the_code_and_the_door_reads_it_back(hub, wire, monkeypatch):
    """The whole chain on the real activity: a read fails with the hub's ``reason`` + ``code``
    → the row carries both → the write of ANOTHER step is held; a degraded read is recorded as
    degraded and holds nothing."""
    real = mcp_client_hub.call_tool

    async def broken(*a, **k):
        raise mcp_client_hub.McpCallError("hỏng", reason="http", code="upstream_unavailable")

    monkeypatch.setattr(mcp_client_hub, "call_tool", broken)
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _call(hub, step_id="s_read", tool="ticket_get", compiled_effects="read")
    row = _ledger_steps(hub)["s_read"]
    assert (row["status"], row["error_reason"], row["error_code"], row["degraded"]) == (
        "failed", "http", "upstream_unavailable", False)
    monkeypatch.setattr(mcp_client_hub, "call_tool", real)
    with pytest.raises(mcp_call_mod.McpCallActivityError) as held:
        await _call(hub, step_id="s_write")
    assert rf.HELD_CODE in str(held.value) and wire == []


@pytest.mark.asyncio
async def test_a_degraded_read_is_recorded_degraded_and_holds_nothing(hub, wire, monkeypatch):
    real = mcp_client_hub.call_tool

    async def broken(*a, **k):
        raise mcp_client_hub.McpCallError("hỏng", reason="schema")

    monkeypatch.setattr(mcp_client_hub, "call_tool", broken)
    out = await _call(hub, step_id="s_detail", tool="ticket_get", compiled_effects="read",
                      on_tool_error="degrade")
    assert out["degraded"] is True and out["tool_error"] == "schema"
    row = _ledger_steps(hub)["s_detail"]
    assert (row["status"], row["degraded"], row["error_code"]) == ("failed", True, None)
    monkeypatch.setattr(mcp_client_hub, "call_tool", real)
    result = await _call(hub, step_id="s_write")                 # not held
    assert result["ticket_id"] == "SSC-123" and len(wire) == 1


@pytest.mark.asyncio
async def test_a_read_attempt_temporal_still_repeats_does_not_hold_a_parallel_write(hub, wire):
    """Review P1-1 a: the read failed ONE attempt (``upstream_timeout``) and will be repeated —
    its row has no ``finished_at`` yet. A write of a parallel branch in that window goes out;
    once the read's LAST attempt fails (the time is written), the next write is held."""
    _ledger(hub, RUN, "s_read", reason="http", code="upstream_timeout", pending=True)
    result = await _call(hub, step_id="s_write_a")
    assert result["ticket_id"] == "SSC-123" and len(wire) == 1
    with hub._conn() as c:
        hub._exec(c, "UPDATE tool_invocations SET finished_at = NOW() WHERE step_id = 's_read'")
    with pytest.raises(mcp_call_mod.McpCallActivityError) as held:
        await _call(hub, step_id="s_write_b")
    assert rf.HELD_CODE in str(held.value) and len(wire) == 1


@pytest.mark.asyncio
async def test_the_activity_leaves_a_repeated_attempt_open_and_closes_the_last(hub, wire,
                                                                            monkeypatch):
    """The chain on the real activity: a transient read failure with an attempt left is written
    without ``finished_at`` (no hold); the last attempt writes it (hold)."""
    real = mcp_client_hub.call_tool

    async def broken(*a, **k):
        raise mcp_client_hub.McpCallError("chậm", reason="http", code="upstream_timeout")

    monkeypatch.setattr(mcp_client_hub, "call_tool", broken)
    monkeypatch.setattr(rf, "_attempt_left", lambda: True)
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _call(hub, step_id="s_read", tool="ticket_get", compiled_effects="read")
    with hub._conn() as c:
        row = hub._fetchone(c, "SELECT status, finished_at FROM tool_invocations "
                               "WHERE step_id = 's_read'")
    assert row["status"] == "failed" and row["finished_at"] is None
    monkeypatch.setattr(mcp_client_hub, "call_tool", real)
    assert (await _call(hub, step_id="s_write_a"))["ticket_id"] == "SSC-123"

    monkeypatch.setattr(mcp_client_hub, "call_tool", broken)
    monkeypatch.setattr(rf, "_attempt_left", lambda: False)        # Temporal's last attempt
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _call(hub, step_id="s_read", tool="ticket_get", compiled_effects="read")
    monkeypatch.setattr(mcp_client_hub, "call_tool", real)
    with pytest.raises(mcp_call_mod.McpCallActivityError) as held:
        await _call(hub, step_id="s_write_b")
    assert rf.HELD_CODE in str(held.value) and len(wire) == 1


@pytest.mark.asyncio
async def test_a_write_that_already_succeeded_is_reused_not_held(hub, wire):
    """Review P1-1 b: write ``s_write`` reached the system, the worker died before the activity
    completed, a sibling then faulted. Temporal's retry of ``s_write`` returns the stored outcome
    (zero outbound calls) instead of being refused as "held" for a write that already left."""
    key = mcp_call_mod.idempotency_key(RUN, "s_write")
    with hub._conn() as c:
        hub._exec(c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
                     "server_key, tool_name, status, attempts, request_redacted, "
                     "response_redacted, latency_ms, finished_at) "
                     "VALUES (?,?,?,?,'ssc','ticket_create','succeeded',1,?,?,12,NOW())",
                  (key, TENANT, RUN, "s_write", hub._json({}), hub._json({"ticket_id": "SSC-9"})))
    _ledger(hub, RUN, "s_read", reason="schema")
    before = rf.HELD.labels("mcp_write")._value.get()
    result = await _call(hub, step_id="s_write")
    assert (result["reused"], result["ticket_id"]) == (True, "SSC-9")
    assert wire == [] and rf.HELD.labels("mcp_write")._value.get() == before
    with pytest.raises(mcp_call_mod.McpCallActivityError):       # a NEW write is still held
        await _call(hub, step_id="s_write_2")
    assert wire == []


# ── PG: the handoff door (both engines share start_handoff) ──────────────────

TARGET_DEF = {"inputs": [{"name": "ticket", "type": "object", "required": True}],
              "steps": [{"id": "s1", "type": "noop"}]}
PARENT_DEF = {"id": "wf_rf_a", "name": "a", "version": "1",
              "steps": [{"id": "to_next", "type": "handoff",
                         "inputs": {"target_workflow": "wf_rf_b",
                                    "inputs": {"ticket": "${ticket}"},
                                    "item_key": "${ticket.key}"}},
                        {"id": "after", "type": "noop"}]}


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, "
                             "owner_sub) VALUES (%s,%s,'',%s)", (WORKER, TENANT, ACTOR))
        for wf, definition in (("wf_rf_a", PARENT_DEF), ("wf_rf_b", TARGET_DEF)):
            pg_store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id,"
                                 " created_by, definition_json) VALUES (%s,%s,%s,'published',"
                                 "%s,%s,%s::jsonb)",
                           (wf, TENANT, wf, WORKER, ACTOR, json.dumps(definition)))
    return pg_store


def _parent_run(store, tmp_path) -> str:
    return store.create_run(workflow_id="wf_rf_a", workflow_version="",
                            inputs={"chain": TENANT, "_on_behalf_of": ACTOR},
                            workspace=str(tmp_path), initiator=ACTOR)


def _hand(store, parent: str) -> dict:
    from services.runtime.activities.handoff import start_handoff

    return start_handoff(store, {"parent_run_id": parent, "step_id": "to_next",
                                 "target_workflow": "wf_rf_b",
                                 "inputs": {"ticket": {"key": "AMS-1"}}, "item_key": "AMS-1"})


def _children(store) -> list[str]:
    with store._conn() as c:
        return [r["run_id"] for r in store._fetchall(
            c, "SELECT run_id FROM runs WHERE workflow_id = 'wf_rf_b'")]


def test_a_handoff_after_a_system_fault_is_refused_and_mints_no_run(store, tmp_path):
    from services.runtime.triggers.targets import SpawnRefused

    parent = _parent_run(store, tmp_path)
    _ledger(store, parent, "s03a_get_order_history[0]", reason="schema")
    before = rf.HELD.labels("handoff")._value.get()
    with pytest.raises(SpawnRefused) as err:
        _hand(store, parent)
    assert err.value.code == rf.HELD_CODE and err.value.retryable is False
    assert _children(store) == []
    assert rf.HELD.labels("handoff")._value.get() == before + 1


def test_the_temporal_activity_maps_the_hold_to_a_non_retryable_error(store, tmp_path,
                                                                      monkeypatch):
    from temporalio.exceptions import ApplicationError

    from services.runtime import store as store_mod
    from services.runtime.activities import handoff

    parent = _parent_run(store, tmp_path)
    _ledger(store, parent, "s03a_get_order_history[0]", reason="schema")
    monkeypatch.setattr(store_mod, "Store", lambda: store)
    with pytest.raises(ApplicationError) as err:
        asyncio.run(handoff.start_handoff_run(
            {"parent_run_id": parent, "step_id": "to_next", "target_workflow": "wf_rf_b",
             "inputs": {"ticket": {"key": "AMS-1"}}, "item_key": "AMS-1"}))
    assert err.value.type == rf.HELD_CODE and err.value.non_retryable is True
    assert _children(store) == []


@pytest.mark.parametrize("fault", [
    {"reason": "http", "code": "upstream_forbidden"},
    {"reason": "schema", "code": "invalid_arguments"},
    {"reason": "timeout", "code": None, "degraded": True},
])
def test_a_business_answer_or_a_declared_degrade_still_hands_on(store, tmp_path, fault):
    parent = _parent_run(store, tmp_path)
    _ledger(store, parent, "s03a[0]", **fault)
    assert _hand(store, parent)["run_id"] in _children(store)


def test_the_dev_executor_fails_the_run_at_the_held_handoff(store, tmp_path, monkeypatch):
    """The in-process engine reaches the SAME door: a run whose ledger already holds a system
    fault fails at its handoff step, the child is never minted, the step after never runs."""
    from services.runtime import parse_workflow
    from services.runtime.executor import Executor

    real, seen = store.create_run, []

    def create_run(*a, **k):                              # the first run created = the parent
        run_id = real(*a, **k)
        if not seen:
            seen.append(run_id)
            _ledger(store, run_id, "s03a_get_order_history[0]", reason="schema")
        return run_id

    monkeypatch.setattr(store, "create_run", create_run)

    async def go() -> str:
        return await Executor(store, tmp_path).run_sync(
            parse_workflow(PARENT_DEF),
            {"chain": TENANT, "_on_behalf_of": ACTOR, "ticket": {"key": "AMS-1"}},
            initiator=ACTOR)

    parent = store.get_run(asyncio.run(go()))
    assert parent["status"] == "failed"
    with store._conn() as c:
        error = store._fetchone(c, "SELECT error FROM runs WHERE run_id = %s",
                                (parent["run_id"],))["error"]
        steps = {r["step_id"]: r["status"] for r in store._fetchall(
            c, "SELECT step_id, status FROM run_steps WHERE run_id = %s", (parent["run_id"],))}
    assert rf.HELD_CODE in (error or "")
    assert _children(store) == []
    assert steps == {"to_next": "failed"}
