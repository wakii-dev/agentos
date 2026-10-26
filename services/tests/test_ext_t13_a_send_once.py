"""mcp-external-gateway T-13 A1 — an external WRITE reaches the vendor at most once across
activity attempts, whatever ends the first attempt after the dial.

Before: the ``running`` claim of ``tool_invocations`` was committed only with the outcome,
so a non-``McpCallError`` fault after the send (or an activity timeout / worker crash)
rolled it back and the Temporal retry re-claimed the key and sent again.

Red when reverted:
  * the durable claim commit (``durable_claim`` in ``activities/mcp_call``)
    → ``test_a_fault_after_the_dial_never_resends_on_retry`` (2 sends)
  * ``non_retryable=True`` on the outcome-unknown refusal
    → ``test_the_outcome_unknown_refusal_is_non_retryable``
  * ``external_write`` forcing the run/step key → ``test_idempotency_none_is_ignored_…``
"""
from __future__ import annotations

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod

from ._ext_t10_support import (  # noqa: F401 - pytest fixtures
    RUN, SERVER, WRITE_ARGS, approve, connect, ctx, seed, vault, wire,
)


def _setup(store, vault):
    with store._conn() as conn:
        seed(conn)
        connect(conn, vault)
        approve(conn, arguments=WRITE_ARGS)


async def _write(store, vault, idempotency="run_step"):
    return await mcp_call_mod.mcp_call(
        ctx(store, vault), run_id=RUN, step_id="reply", server=SERVER, tool="reply_comment",
        arguments=dict(WRITE_ARGS), idempotency=idempotency, compiled_effects="write")


def _ledger(store):
    with store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, error_reason FROM tool_invocations "
                        "WHERE step_id = 'reply'")
            return [dict(r) for r in cur.fetchall()]


class _CrashAfterSend:
    """The vendor got the request; then the worker side fails with a non-McpCallError."""

    def __init__(self, wire):
        self.wire = wire

    async def __call__(self, *args, **kwargs):
        await self.wire(*args, **kwargs)
        raise RuntimeError("worker lost the response after the send")


@pytest.mark.asyncio
async def test_a_fault_after_the_dial_never_resends_on_retry(pg_store, vault, wire,
                                                             monkeypatch):
    from services.runtime.tools import mcp_wire

    _setup(pg_store, vault)
    monkeypatch.setattr(mcp_wire, "call_tool", _CrashAfterSend(wire))
    with pytest.raises(RuntimeError):
        await _write(pg_store, vault)                      # attempt 1: sent, then crashed
    assert len(wire.calls) == 1
    assert _ledger(pg_store) == [{"status": "running", "error_reason": None}]  # durable
    monkeypatch.setattr(mcp_wire, "call_tool", wire)     # the vendor would answer now
    with pytest.raises(mcp_call_mod.McpCallActivityError, match="không gửi lại") as exc:
        await _write(pg_store, vault)                      # attempt 2 (Temporal retry)
    assert exc.value.non_retryable is True
    assert len(wire.calls) == 1                            # exactly one send
    assert _ledger(pg_store) == [{"status": "failed", "error_reason": "outcome_unknown"}]


@pytest.mark.asyncio
async def test_the_outcome_unknown_refusal_is_non_retryable(pg_store, vault, wire):
    from services.runtime.tools.mcp_client_hub import McpCallError

    _setup(pg_store, vault)
    wire.answers["meta-pages_reply_comment"] = McpCallError(
        "outcome unknown", reason="http", code="conflict")
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await _write(pg_store, vault)
    wire.answers.pop("meta-pages_reply_comment")
    with pytest.raises(mcp_call_mod.McpCallActivityError, match="không gửi lại") as exc:
        await _write(pg_store, vault)
    assert exc.value.non_retryable is True and len(wire.calls) == 1


@pytest.mark.asyncio
async def test_idempotency_none_is_ignored_for_an_external_write(pg_store, vault, wire,
                                                                 monkeypatch):
    from services.runtime.tools import mcp_wire

    _setup(pg_store, vault)
    monkeypatch.setattr(mcp_wire, "call_tool", _CrashAfterSend(wire))
    with pytest.raises(RuntimeError):
        await _write(pg_store, vault, idempotency="none")
    monkeypatch.setattr(mcp_wire, "call_tool", wire)
    with pytest.raises(mcp_call_mod.McpCallActivityError, match="không gửi lại"):
        await _write(pg_store, vault, idempotency="none")
    assert len(wire.calls) == 1
    assert wire.calls[0]["idempotency_key"].startswith("sha256:")


@pytest.mark.asyncio
async def test_a_refusal_before_the_dial_still_allows_a_clean_retry(pg_store, vault, wire,
                                                                     monkeypatch):
    """Control: a fault BEFORE the durable commit (nothing sent) rolls the claim back."""
    from services.runtime.tools import mcp_external_call

    _setup(pg_store, vault)
    real = mcp_external_call.egress_context_for

    def _boom(*a, **k):
        raise RuntimeError("definition unreadable")

    monkeypatch.setattr(mcp_external_call, "egress_context_for", _boom)
    with pytest.raises(RuntimeError):
        await _write(pg_store, vault)
    assert _ledger(pg_store) == [] and wire.calls == []
    monkeypatch.setattr(mcp_external_call, "egress_context_for", real)
    result = await _write(pg_store, vault)
    assert result["reused"] is False and len(wire.calls) == 1
