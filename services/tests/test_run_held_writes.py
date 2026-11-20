"""What a run HELD after a system fault is kept for the "Chạy lỗi" detail (#2352, B 2026-11-20;
spec approvals-rejected-block-failed-runs R-3, R-4, D-2). OQ-4 = A is unchanged — nothing leaves
— but the write the door kept back is recorded (``run_held_writes``) with its REDACTED payload so
AMS can finish by hand.

Pure part: the size bounds (:func:`clip`, :func:`summarize`). PG part (run via
``scripts/test-eks.sh``): the two real doors on a real run — ``activities.mcp_call`` (the request
as the ledger would store it) and ``activities.handoff.start_handoff`` (target + business inputs).

Red when reverted (each on its own):
  * ``hold_write_after_fault`` not passing ``held=`` → ``test_the_mcp_door_records_*`` fails;
  * ``_hold_system_fault`` not passing ``held=`` → ``test_the_handoff_door_records_*`` fails;
  * ``record`` raising instead of logging → ``test_a_recording_error_never_lets_the_write_out``;
  * the redactor skipped (raw arguments / inputs stored) → the ``*_records_*`` tests fail (the
    redactor is replaced by a marker, the payload must be the marker's output);
  * ``clip`` not bounding strings / items → ``test_clip_*``.
"""
from __future__ import annotations

import pytest

from services.runtime import run_faults as rf
from services.runtime import run_held_writes as rhw
from services.runtime.activities import mcp_call as mcp_call_mod
from services.tests.test_run_faults import (  # noqa: F401 - fixtures: hub, wire, store
    TENANT, _children, _ledger, _parent_run, hub, store, wire)


# ── pure: size bounds ────────────────────────────────────────────────────────

def test_clip_keeps_a_short_value_and_marks_a_long_string():
    assert rhw.clip({"comment_body": "ngắn", "n": 3}) == ({"comment_body": "ngắn", "n": 3}, False)
    value, cut = rhw.clip({"comment_body": "x" * (rhw.TEXT_MAX + 5)})
    assert cut is True and value["comment_body"] == "x" * rhw.TEXT_MAX + rhw.CUT


def test_clip_bounds_items_per_level_and_nested_strings():
    value, cut = rhw.clip({"rows": list(range(rhw.ITEMS_MAX + 3))})
    assert cut is True and len(value["rows"]) == rhw.ITEMS_MAX
    value, cut = rhw.clip([{"note": "y" * 20}], limit=10)
    assert cut is True and value == [{"note": "y" * 10 + rhw.CUT}]
    assert rhw.clip({f"k{i}": i for i in range(rhw.ITEMS_MAX + 1)})[1] is True


def test_summarize_is_compact_json_cut_at_the_limit():
    assert rhw.summarize({"orderCode": "B-0002", "isPayment": True}) == (
        '{"orderCode": "B-0002", "isPayment": true}', False)
    text, cut = rhw.summarize({"blob": "z" * 2000})
    assert cut is True and len(text) == rhw.SUMMARY_MAX + len(rhw.CUT) and text.endswith(rhw.CUT)
    assert rhw.summarize(None) == ("", False)


# ── PG: the two doors on a real run ──────────────────────────────────────────

def _held(store, run_id):
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT * FROM run_held_writes WHERE run_id = %s ORDER BY id", (run_id,))]


@pytest.fixture
def masked(monkeypatch):
    """The ledger's redactor replaced by a visible marker: a stored payload equal to the marker's
    output proves it went through ``mcp_call._redact`` (never the raw arguments)."""
    def fake(payload, tenant_id):
        return {"__masked__": sorted(payload), "tenant": tenant_id}

    monkeypatch.setattr(mcp_call_mod, "_redact", fake)
    return fake


async def _write(store, run_id, *, step_id="s05_jira_add_comment"):
    ctx = {"store": store, "run_id": run_id, "initiator": "finance.lead",
           "vars": {"chain": TENANT}, "principal_token": "usertok"}
    return await mcp_call_mod.mcp_call(
        ctx, run_id=run_id, step_id=step_id, server="ssc", tool="ticket_create",
        arguments={"requester": "finance.lead", "note": "Kết luận: đơn B đã thanh toán."},
        idempotency="run_step")


@pytest.mark.asyncio
async def test_the_mcp_door_records_the_held_write_with_its_redacted_request(  # noqa: F811
        hub, store, wire, masked, tmp_path):  # noqa: F811
    run_id = _parent_run(store, tmp_path)
    _ledger(store, run_id, "s03a_get_order_history[0]", reason="schema")
    before = rhw.RECORDED.labels("mcp_write", "recorded")._value.get()
    with pytest.raises(mcp_call_mod.McpCallActivityError) as err:
        await _write(store, run_id)
    assert rf.HELD_CODE in str(err.value) and wire == []          # still held, nothing left
    (row,) = _held(store, run_id)
    assert (row["kind"], row["step_id"], row["server_key"], row["tool_name"]) == (
        "mcp_write", "s05_jira_add_comment", "ssc", "ticket_create")
    assert (row["tenant_id"], row["target_workflow"], row["payload_truncated"]) == (
        TENANT, None, False)
    assert row["payload_redacted"] == {"__masked__": ["note", "requester"], "tenant": TENANT}
    assert row["held_at"] is not None
    assert rhw.RECORDED.labels("mcp_write", "recorded")._value.get() == before + 1
    with pytest.raises(mcp_call_mod.McpCallActivityError):        # held twice: still ONE row
        await _write(store, run_id)
    assert len(_held(store, run_id)) == 1


@pytest.mark.asyncio
async def test_a_clean_write_records_nothing(hub, store, wire, tmp_path):  # noqa: F811
    run_id = _parent_run(store, tmp_path)
    assert (await _write(store, run_id))["ticket_id"] == "SSC-123"
    assert _held(store, run_id) == []


def test_the_handoff_door_records_the_target_and_the_redacted_business_inputs(  # noqa: F811
        store, masked, tmp_path):  # noqa: F811
    from services.runtime.activities.handoff import start_handoff
    from services.runtime.triggers.targets import SpawnRefused

    parent = _parent_run(store, tmp_path)
    _ledger(store, parent, "s03a_get_order_history[0]", reason="schema")
    with pytest.raises(SpawnRefused):
        start_handoff(store, {"parent_run_id": parent, "step_id": "to_next",
                              "target_workflow": "wf_rf_b", "item_key": "AMS-1",
                              "inputs": {"ticket": {"key": "AMS-1"}, "ticket_note": "Ghi chú",
                                         "_handoff": {"x": 1}, "chain": TENANT}})
    assert _children(store) == []
    (row,) = _held(store, parent)
    assert (row["kind"], row["step_id"], row["target_workflow"]) == (
        "handoff", "to_next", "wf_rf_b")
    assert (row["server_key"], row["tool_name"]) == (None, None)
    # platform keys (``_*``, ``chain``) never reach the screen; the rest went through the redactor
    assert row["payload_redacted"] == {"__masked__": ["ticket", "ticket_note"], "tenant": TENANT}


def test_a_recording_error_never_lets_the_write_out(store, tmp_path, monkeypatch):  # noqa: F811
    from services.runtime.activities.handoff import start_handoff
    from services.runtime.triggers.targets import SpawnRefused

    parent = _parent_run(store, tmp_path)
    _ledger(store, parent, "s03a[0]", reason="timeout")
    monkeypatch.setattr(rhw, "_INSERT", "INSERT INTO no_such_table VALUES (%s)")
    before = rhw.RECORDED.labels("handoff", "error")._value.get()
    with pytest.raises(SpawnRefused) as err:                     # the hold is the safety property
        start_handoff(store, {"parent_run_id": parent, "step_id": "to_next",
                              "target_workflow": "wf_rf_b", "item_key": "AMS-1",
                              "inputs": {"ticket": {"key": "AMS-1"}}})
    assert err.value.code == rf.HELD_CODE and _children(store) == []
    assert rhw.RECORDED.labels("handoff", "error")._value.get() == before + 1
    assert _held(store, parent) == []


def test_a_run_not_visible_outside_the_callers_transaction_records_nothing(store):  # noqa: F811
    before = rhw.RECORDED.labels("mcp_write", "no_run")._value.get()
    held = rhw.held_write(step_id="s", server="ssc", tool="ticket_create", request_redacted={})
    assert rhw.record(store, tenant_id=TENANT, run_id="run_not_there", held=held) is False
    assert rhw.RECORDED.labels("mcp_write", "no_run")._value.get() == before + 1


def test_the_migration_shape_of_run_held_writes(store):  # noqa: F811
    from services.runtime.migrations import _status_vocab as vocab
    from services.runtime.migrations import approvals_ticket_guard as migration

    with store._conn() as c:
        migration.apply_postgres(c)
        migration.apply_postgres(c)                              # idempotent
        rls = store._fetchone(c, "SELECT relrowsecurity FROM pg_class WHERE relname = %s",
                              (rhw.TABLE,))
        check = store._fetchone(
            c, "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conname = %s",
            (vocab.constraint_name(rhw.TABLE, "kind"),))
    assert rls["relrowsecurity"] is True
    assert all(f"'{door}'" in check["def"] for door in rf.DOORS)
    assert set(vocab.values(rhw.TABLE, "kind")) == set(rf.DOORS)
