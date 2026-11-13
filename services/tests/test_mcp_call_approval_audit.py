"""Approver ↔ executor on the tool-call audit — spec approver-executor-split D-4 / R-4.

A step gated by an approved approval records ``approval_id`` + ``approved_by`` (the human
decider; ``system:auto`` ⇒ the person in ``on_behalf_of``) on ``tool.call.succeeded`` and
``tool.call.failed``, beside ``acting_as`` (whose credential ran). Real PostgreSQL clone +
real DDL + the real ``mcp_call`` activity; the only stub is the wire (``mcp_wire._post_once``).

Red when reverted (``mcp_call`` stops spreading ``approval_audit_fields``):
  * ``test_gated_write_records_the_approver_beside_the_executor``
  * ``test_auto_approved_gate_records_the_person_not_the_rule``
  * ``test_refused_call_still_records_the_approver``
"""
from __future__ import annotations

import json

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools.mcp_approval_audit import approval_audit_fields

from ._mcp_credentials_support import REQUESTER, RUN, SERVER, vault  # noqa: F401 - fixture
from .test_mcp_person_pat import (  # noqa: F401 - pytest fixtures
    APPROVER,
    PAT_RUNNER,
    WRITE,
    _approve,
    _auto_approve,
    _ctx,
    _register,
    db,
    wire,
)


def _payload(pg_store, event_type: str) -> dict:
    with pg_store._conn() as conn:
        row = pg_store._fetchone(
            conn, "SELECT payload_json FROM audit_events WHERE event_type = ? AND run_id = ? "
                  "ORDER BY id DESC LIMIT 1", (event_type, RUN))
    assert row is not None, f"no {event_type} audit row"
    payload = row["payload_json"]
    return json.loads(payload) if isinstance(payload, str) else payload


async def _run(pg_store, vault, *, step: str, server: str):  # noqa: F811 - fixture value
    return await mcp_call_mod.mcp_call(
        _ctx(pg_store, vault), run_id=RUN, step_id=step, server=server, tool="search",
        arguments={"q": "x"}, idempotency="none", compiled_effects="read")


@pytest.mark.asyncio
async def test_gated_write_records_the_approver_beside_the_executor(pg_store, db, vault, wire):
    """``s_note`` runs on the runner's PAT and is gated (via ``s_grant``) by ``s_ok``."""
    _register(db, vault, REQUESTER, PAT_RUNNER)
    _approve(db, decided_by=APPROVER, approval_id="appr_human")
    await _run(pg_store, vault, step="s_note", server=WRITE)
    payload = _payload(pg_store, "tool.call.succeeded")
    assert (payload["approval_id"], payload["approved_by"]) == ("appr_human", APPROVER)
    assert (payload["requester"], payload["acting_as"]) == (REQUESTER, REQUESTER)
    assert PAT_RUNNER not in json.dumps(payload)


@pytest.mark.asyncio
async def test_auto_approved_gate_records_the_person_not_the_rule(pg_store, db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    _auto_approve(db, on_behalf_of=APPROVER, approval_id="appr_auto")
    await _run(pg_store, vault, step="s_note", server=WRITE)
    payload = _payload(pg_store, "tool.call.succeeded")
    assert (payload["approval_id"], payload["approved_by"]) == ("appr_auto", APPROVER)
    assert payload["approved_by"] != "system:auto"


@pytest.mark.asyncio
async def test_ungated_step_records_no_approver(pg_store, db, vault, wire):
    """``s_read`` has no approval ancestor: the keys exist and are null (never guessed)."""
    _register(db, vault, REQUESTER, PAT_RUNNER)
    _approve(db, decided_by=APPROVER)        # gates s_grant/s_note, NOT s_read
    await _run(pg_store, vault, step="s_read", server=SERVER)
    payload = _payload(pg_store, "tool.call.succeeded")
    assert (payload["approval_id"], payload["approved_by"]) == (None, None)


@pytest.mark.asyncio
async def test_refused_call_still_records_the_approver(pg_store, db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    _approve(db, decided_by=APPROVER, approval_id="appr_human")
    wire[1]["status"] = 403
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _run(pg_store, vault, step="s_note", server=WRITE)
    payload = _payload(pg_store, "tool.call.failed")
    assert (payload["approval_id"], payload["approved_by"]) == ("appr_human", APPROVER)
    assert payload["requester"] == REQUESTER


# ── pure merge with the external-zone egress decision ───────────────────────

def test_egress_hash_matched_approval_wins_and_keeps_the_gate_person():
    gate = {"approval_id": "ap_1", "decided_by": "person.a"}
    assert approval_audit_fields(gate, {"approval_id": "ap_1", "approved_by": "system:auto"}) == {
        "approval_id": "ap_1", "approved_by": "person.a"}
    assert approval_audit_fields(gate, {"approval_id": "ap_0", "approved_by": "person.b"}) == {
        "approval_id": "ap_0", "approved_by": "person.b"}


def test_rule_decider_is_never_recorded_as_the_person():
    assert approval_audit_fields({}, {"approval_id": "ap_0", "approved_by": "system:auto"}) == {
        "approval_id": "ap_0", "approved_by": None}
    assert approval_audit_fields({}) == {"approval_id": None, "approved_by": None}
