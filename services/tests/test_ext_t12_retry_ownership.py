"""mcp-external-gateway T-12 — ONE retry owner per layer on the external zone (R-9, AD-T5-1 d).

Found by the kind lane (``scripts/e2e/external_e2e.py`` G-4 / P-5): a write answered 429 reached
the vendor 3 times (Temporal re-ran the activity: the ledger key of a write that provably sent
nothing is not burnt), and one read answered 429 reached it 6 times (the hub repeated the
adapter, which had already spent the profile's ``max_retries``).

Red when reverted:
  * ``McpCallActivityError(non_retryable=external)`` in ``activities/mcp_call``
    → ``test_an_external_failure_is_never_rerun_by_temporal``
  * ``exc.code == _VENDOR_RATE_LIMITED`` in ``mcp_external_call.dial_external``
    → ``test_a_vendor_rate_limit_is_not_repeated_by_the_hub``
"""
from __future__ import annotations

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import mcp_wire
from services.runtime.tools.mcp_client_hub import McpCallError

from ._ext_t10_support import (  # noqa: F401 - pytest fixtures
    RUN, SERVER, WRITE_ARGS, approve, connect, ctx, seed, vault, wire,
)


def _setup(store, vault):
    with store._conn() as conn:
        seed(conn)
        return connect(conn, vault)


def _limited() -> McpCallError:
    return McpCallError("meta-pages báo lỗi: đã chạm giới hạn gọi của hãng", reason="http",
                        retryable=True, code="upstream_rate_limited")


@pytest.mark.asyncio
async def test_an_external_failure_is_never_rerun_by_temporal(pg_store, vault, wire):
    _setup(pg_store, vault)
    with pg_store._conn() as conn:
        approve(conn, arguments=WRITE_ARGS)
    wire.answers["meta-pages_reply_comment"] = _limited()
    with pytest.raises(mcp_call_mod.McpCallActivityError) as exc:
        await mcp_call_mod.mcp_call(
            ctx(pg_store, vault), run_id=RUN, step_id="reply", server=SERVER,
            tool="reply_comment", arguments=dict(WRITE_ARGS), idempotency="run_step",
            compiled_effects="write")
    assert exc.value.non_retryable is True                  # Temporal: no second attempt
    assert exc.value.type == "McpCallActivityError" and exc.value.reason == "http"
    assert exc.value.code == "upstream_rate_limited"  # #2082: the hub's code reaches report[]
    assert exc.value.details == ({"reason": "http", "code": "upstream_rate_limited"},)
    assert len(wire.calls) == 1
    # an internal-zone failure keeps the Temporal retry (its MCP servers honour the key)
    assert mcp_call_mod.McpCallActivityError("x", reason="http").non_retryable is False


@pytest.mark.asyncio
async def test_a_vendor_rate_limit_is_not_repeated_by_the_hub(pg_store, vault, wire,
                                                              monkeypatch):
    monkeypatch.setattr(mcp_wire, "_backoff", lambda attempt: 0)
    _setup(pg_store, vault)
    wire.answers["meta-pages_list_comments"] = _limited()
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await mcp_call_mod.mcp_call(
            ctx(pg_store, vault), run_id=RUN, step_id="read", server=SERVER,
            tool="list_comments", arguments={"post_id": "P-1"}, idempotency="none",
            compiled_effects="read")
    assert len(wire.calls) == 1        # the adapter already spent the profile's budget
    # control: any other retryable failure of a READ is still repeated by the hub
    wire.calls.clear()
    wire.answers["meta-pages_list_comments"] = McpCallError(
        "cổng ngoài tạm lỗi", reason="http", retryable=True, code="upstream_unavailable")
    with pytest.raises(mcp_call_mod.McpCallActivityError):
        await mcp_call_mod.mcp_call(
            ctx(pg_store, vault), run_id=RUN, step_id="read", server=SERVER,
            tool="list_comments", arguments={"post_id": "P-1"}, idempotency="none",
            compiled_effects="read")
    assert len(wire.calls) == 1 + mcp_wire.MAX_RETRIES
