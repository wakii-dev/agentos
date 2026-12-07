"""#2396 — a failed READ that the SAME step later re-ran successfully is not a fault.

Chain (CI runs run_e5017f09bf2841bf / run_5e6f6ef575da43b4, FADS-52431): a read step fails
``auth`` / ``session_expired`` (needs_person) -> run parks ``awaiting_login`` -> the person logs
in -> the same ``step_id`` is dispatched again and SUCCEEDS -> ``start_handoff`` refused with
``SystemFaultHeld``. A read's ledger key is ``once:<uuid>`` (idempotency ``none``), so the second
attempt is a NEW ``tool_invocations`` row; the failed row was never overwritten and counted as a
final fault for ever.

Rule under test (``run_faults.system_faults``): a failed row is dropped when the SAME tenant +
run + step_id (whole string, ``[i]`` suffix included) + server + tool has a ``succeeded`` row with
``finished_at`` later than the failure's ``COALESCE(finished_at, started_at)``.

PG part (run via ``scripts/test-eks.sh``), real ledger through the real ``mcp_call`` /
``system_faults`` / ``start_handoff`` / ``auto_run_failure._apply``.

Red when reverted (drop the NOT EXISTS from ``system_faults``): the ``*_cleared_*`` tests fail;
the ``*_kept_*`` guards stay green either way (they pin that the fix does not widen).
"""
from __future__ import annotations

import uuid

import pytest

from services.runtime import auto_run_failure as arf
from services.runtime import run_faults as rf
from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import mcp_client_hub
from services.runtime.triggers.spawn import mint_spawned_run, spawn_key
from services.tests.test_run_faults import (  # noqa: F401 - pytest fixtures + helpers
    TENANT,
    _children,
    _hand,
    _parent_run,
    hub,
    store,
    wire,
)

SERVER, TOOL = "lc-rsa-order-read", "getOrderHistory"


def _row(store, run_id, step_id, *, status, at, started=None, server=SERVER, tool=TOOL,
         tenant=TENANT, reason="auth", code="session_expired"):
    """One ledger row. ``at``: seconds from now of ``finished_at`` (``None`` = pending, no time);
    ``started``: seconds from now of ``started_at`` (default now)."""
    failed = status == "failed"
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
               "server_key, tool_name, status, error_reason, error_code, request_redacted, "
               "started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?, "
               "NOW() + make_interval(secs => ?), "
               + ("NULL)" if at is None else "NOW() + make_interval(secs => ?))"),
            (f"once:{uuid.uuid4().hex}", tenant, run_id, step_id, server, tool, status,
             reason if failed else None, code if failed else None, store._json({}),
             float(started or 0), *(() if at is None else (float(at),))))


def _faults(store, run_id, **kw):
    with store._conn() as c:
        return rf.system_faults(store, c, run_id, tenant_id=TENANT, **kw)


# ── the real chain: activity fails, activity succeeds, handoff goes ──────────

async def _read(store, run_id, step_id):
    ctx = {"store": store, "run_id": run_id, "initiator": "finance.lead",
           "vars": {"chain": TENANT}, "principal_token": "usertok"}
    return await mcp_call_mod.mcp_call(
        ctx, run_id=run_id, step_id=step_id, server="ssc", tool="ticket_get",
        arguments={"requester": "finance.lead"}, idempotency="none", compiled_effects="read")


@pytest.mark.asyncio
async def test_a_read_that_failed_session_expired_then_succeeded_is_cleared_and_hands_on(
        hub, store, wire, monkeypatch, tmp_path):
    parent = _parent_run(store, tmp_path)
    real = mcp_client_hub.call_tool

    async def expired(*a, **k):
        raise mcp_client_hub.McpCallError("hết phiên", reason="auth", code="session_expired")

    monkeypatch.setattr(mcp_client_hub, "call_tool", expired)
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _read(store, parent, "s00a_get_boom_status")
    assert [f.step_id for f in _faults(store, parent, final_only=True)] == [
        "s00a_get_boom_status"]                       # held while the person has not logged in

    monkeypatch.setattr(mcp_client_hub, "call_tool", real)      # after re-login: same step_id
    assert (await _read(store, parent, "s00a_get_boom_status"))["ticket_id"] == "SSC-123"
    with store._conn() as c:                                     # two rows: the fix needs both
        rows = store._fetchall(c, "SELECT status FROM tool_invocations WHERE run_id = %s "
                                  "ORDER BY started_at", (parent,))
    assert [r["status"] for r in rows] == ["failed", "succeeded"]
    assert _faults(store, parent, final_only=True) == []
    assert _faults(store, parent) == []
    assert _hand(store, parent)["run_id"] in _children(store)


# ── cleared ──────────────────────────────────────────────────────────────────

def test_a_later_success_of_the_same_step_clears_the_fault_cleared_case(store):
    _row(store, "run_c1", "s00a", status="failed", at=-30)
    _row(store, "run_c1", "s00a", status="succeeded", at=-10)
    assert _faults(store, "run_c1", final_only=True) == []
    assert _faults(store, "run_c1") == []


def test_a_for_each_item_cleared_by_its_own_retry_cleared_case(store):
    _row(store, "run_c2", "s01[0]", status="failed", at=-30)
    _row(store, "run_c2", "s01[0]", status="succeeded", at=-10)
    assert _faults(store, "run_c2") == []


def test_a_system_fault_rerun_ok_is_cleared_too_cleared_case(store):
    _row(store, "run_c3", "s02", status="failed", at=-30, reason="http", code="upstream_timeout")
    _row(store, "run_c3", "s02", status="succeeded", at=-5)
    assert _faults(store, "run_c3") == []


def test_a_pending_failed_row_is_cleared_by_a_later_success_cleared_case(store):
    """finished_at NULL (Temporal attempt left): compared by started_at, auto_run_failure sees it
    (final_only False) and must not count it once the step later succeeded."""
    _row(store, "run_c4", "s03", status="failed", at=None, started=-30)
    _row(store, "run_c4", "s03", status="succeeded", at=-10)
    assert _faults(store, "run_c4") == []


def test_auto_run_failure_resolves_not_opens_after_a_cleared_fault_cleared_case(store, tmp_path):
    trigger, key = "wf_2396#ticket0", "FADS-52431"
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status, domain, "
                       "definition_json) VALUES ('wf_2396',%s,'wf_2396','published','ams','{}'"
                       "::jsonb)", (TENANT,))

    def root(version):
        return mint_spawned_run(
            store, key=spawn_key("ticket", trigger, key, version), tenant_id=TENANT,
            origin="ticket", source_ref=trigger, item_key=key, item_version=version,
            workflow_id="wf_2396", inputs={"chain": TENANT}, initiator="ticket",
            workspace=str(tmp_path)).run_id

    with store._conn() as c:
        assert arf._apply(store, c, root("v1"), "failed") == ["opened"]
    run = root("v2")
    _row(store, run, "s00a", status="failed", at=None, started=-30)
    _row(store, run, "s00a", status="succeeded", at=-10)
    with store._conn() as c:
        assert arf._apply(store, c, run, "succeeded") == ["resolved_rerun"]
        status = [r["status"] for r in store._fetchall(
            c, "SELECT status FROM auto_run_failures ORDER BY id")]
    assert status == ["resolved_rerun"]


# ── kept (guards: the fix never widens) ──────────────────────────────────────

def test_an_unresolved_failure_is_still_held_kept_case(store, tmp_path):
    parent = _parent_run(store, tmp_path)
    _row(store, parent, "s00a", status="failed", at=-10)
    assert [f.step_id for f in _faults(store, parent, final_only=True)] == ["s00a"]
    from services.runtime.triggers.targets import SpawnRefused

    with pytest.raises(SpawnRefused) as err:
        _hand(store, parent)
    assert err.value.code == rf.HELD_CODE and _children(store) == []


def test_a_success_of_another_step_does_not_clear_kept_case(store):
    _row(store, "run_k1", "s00a", status="failed", at=-30)
    _row(store, "run_k1", "s00b", status="succeeded", at=-10)
    assert [f.step_id for f in _faults(store, "run_k1")] == ["s00a"]


@pytest.mark.parametrize("ok", [{"tool": "otherTool"}, {"server": "other-server"}])
def test_a_success_of_another_tool_or_server_in_the_step_does_not_clear_kept_case(store, ok):
    _row(store, "run_k2", "s00a", status="failed", at=-30)
    _row(store, "run_k2", "s00a", status="succeeded", at=-10, **ok)
    assert [f.step_id for f in _faults(store, "run_k2")] == ["s00a"]


def test_a_failure_without_step_id_is_not_changed_by_a_success_kept_case(store):
    """step_id NULL never matches (``=`` on NULL): the later success changes nothing. (Today
    ``system_faults`` skips a NULL-step row via ``step_id == exclude_step`` when no step is
    excluded; the guard pins "unchanged", not that older behaviour.)"""
    _row(store, "run_k3", None, status="failed", at=-30)
    before = _faults(store, "run_k3")
    _row(store, "run_k3", None, status="succeeded", at=-10)
    assert _faults(store, "run_k3") == before
    assert [f.step_id for f in _faults(store, "run_k3", exclude_step="zzz")] == [""]


def test_a_success_of_another_run_or_tenant_does_not_clear_kept_case(store):
    _row(store, "run_k4", "s00a", status="failed", at=-30)
    _row(store, "run_k4_other", "s00a", status="succeeded", at=-10)
    _row(store, "run_k4", "s00a", status="succeeded", at=-10, tenant="longchau")
    assert [f.step_id for f in _faults(store, "run_k4")] == ["s00a"]


def test_a_success_older_than_the_failure_does_not_clear_kept_case(store):
    _row(store, "run_k5", "s00a", status="succeeded", at=-30)
    _row(store, "run_k5", "s00a", status="failed", at=-10)
    assert [f.step_id for f in _faults(store, "run_k5")] == ["s00a"]


def test_a_success_unfinished_or_older_than_a_pending_start_is_kept_kept_case(store):
    _row(store, "run_k6", "s00a", status="failed", at=None, started=-10)
    _row(store, "run_k6", "s00a", status="succeeded", at=-30)       # finished before it began
    _row(store, "run_k6", "s00a", status="succeeded", at=None, started=-5)   # no finish time
    assert [f.step_id for f in _faults(store, "run_k6")] == ["s00a"]


def test_a_for_each_item_failed_while_a_sibling_item_succeeded_is_kept_kept_case(store):
    _row(store, "run_k7", "s01[0]", status="failed", at=-30)
    _row(store, "run_k7", "s01[1]", status="succeeded", at=-10)
    assert [f.step_id for f in _faults(store, "run_k7")] == ["s01[0]"]


def test_a_failed_row_is_not_cleared_by_a_later_failure_kept_case(store):
    _row(store, "run_k8", "s00a", status="failed", at=-30)
    _row(store, "run_k8", "s00a", status="failed", at=-10)
    assert len(_faults(store, "run_k8")) == 2


# ── cleared by later business answer (CI TADS-67881 run_308cb97bf6c94102) ────

@pytest.mark.parametrize("reason,code", [
    ("not_permitted", None),
    ("http", "not_found"),
    ("http", "upstream_forbidden"),
])
def test_a_later_business_answer_clears_session_expired_cleared_case(store, reason, code):
    """After awaiting_login re-login, RSA answering 403/404 (BUSINESS) clears the stale
    session_expired row of the same step + server + tool so handoff is not falsely held."""
    run = f"run_biz_{reason}_{code or 'none'}"
    _row(store, run, "s01a_get_order_history[0]", status="failed", at=-30,
         reason="auth", code="session_expired")
    _row(store, run, "s01a_get_order_history[0]", status="failed", at=-10,
         reason=reason, code=code)
    assert _faults(store, run, final_only=True) == []
    assert _faults(store, run) == []


@pytest.mark.asyncio
async def test_a_read_that_failed_session_expired_then_got_business_refusal_hands_on(
        hub, store, wire, monkeypatch, tmp_path):
    parent = _parent_run(store, tmp_path)

    async def expired(*a, **k):
        raise mcp_client_hub.McpCallError("hết phiên", reason="auth", code="session_expired")

    async def business_refusal(*a, **k):
        raise mcp_client_hub.McpCallError("không có quyền xem đơn", reason="not_permitted")

    monkeypatch.setattr(mcp_client_hub, "call_tool", expired)
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _read(store, parent, "s01a_get_order_history[0]")
    assert [f.step_id for f in _faults(store, parent, final_only=True)] == [
        "s01a_get_order_history[0]"]

    monkeypatch.setattr(mcp_client_hub, "call_tool", business_refusal)
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _read(store, parent, "s01a_get_order_history[0]")
    assert _faults(store, parent, final_only=True) == []
    assert _faults(store, parent) == []
    assert _hand(store, parent)["run_id"] in _children(store)


def test_a_business_answer_older_or_other_item_does_not_clear_kept_case(store):
    _row(store, "run_k9", "s01[0]", status="failed", at=-30, reason="not_permitted", code=None)
    _row(store, "run_k9", "s01[0]", status="failed", at=-10, reason="auth", code="session_expired")
    assert [f.code for f in _faults(store, "run_k9")] == ["session_expired"]

    _row(store, "run_k10", "s01[0]", status="failed", at=-30, reason="auth", code="session_expired")
    _row(store, "run_k10", "s01[1]", status="failed", at=-10, reason="not_permitted", code=None)
    assert [f.step_id for f in _faults(store, "run_k10")] == ["s01[0]"]



