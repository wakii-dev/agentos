"""mcp-external-gateway T-13 A2/A3/A7 — what an approval binds.

* A2: an authored ``egress_bindings`` (or candidates) key in the step payload is dropped;
  ``egress_bindings`` comes only from ``bindings_for``.
* A3: each binding carries the content the approver sees (``arguments``, string-capped) and
  the tool ``audience``; the hash still covers the FULL arguments.
* A7: the hash binds the vendor connection too — a rebind between approval and send ⇒
  ``content_changed``.

Red when reverted:
  * ``strip_authored`` in ``record_governed_approval_step`` → ``test_authored_bindings_…``
  * ``audience``/``arguments`` in ``approval_binding`` → ``test_binding_carries_…``
  * ``account`` in ``egress_content_hash`` / ``bound_account`` → ``test_a_rebind_…``
"""
from __future__ import annotations

import json

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools import mcp_egress_guard as eg
from services.runtime.tools import vendor_oauth_store as vstore
from services.runtime.tools.mcp_egress_bindings import (
    CANDIDATES_KEY, bindings_for, bound_account, strip_authored,
)

from ._ext_t10_support import (  # noqa: F401 - pytest fixtures
    ACCOUNT, OWNER, RUN, SERVER, TENANT, WORKFLOW, WRITE_ARGS, approve, connect, ctx, seed,
    vault, wire,
)

FORGED = [{"step_id": "reply", "server": SERVER, "tool": "reply_comment",
           "content_hash": "sha256:" + "0" * 64, "external_content": True}]


def _payload(store, approval_id):
    with store._conn() as conn:
        row = store._fetchone(conn, "SELECT payload_json FROM approvals WHERE "
                                    "approval_id = %s", (approval_id,))
    payload = row["payload_json"]
    return json.loads(payload) if isinstance(payload, str) else payload


def test_strip_authored_drops_platform_only_keys():
    out = strip_authored({"summary": "s", eg.BINDINGS_KEY: FORGED, CANDIDATES_KEY: [1]})
    assert out == {"summary": "s"}
    assert eg.BINDINGS_KEY == "egress_bindings"


@pytest.mark.asyncio
async def test_authored_bindings_are_stripped_from_the_approval(pg_store, monkeypatch):
    from services.runtime import workflow as wf_mod

    with pg_store._conn() as conn:
        seed(conn)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    rec = await wf_mod.record_governed_approval_step(
        RUN, "approve", "lead", "Duyệt", False, None,
        {"summary": "Duyệt", eg.BINDINGS_KEY: FORGED})   # no candidates ⇒ nothing bound
    payload = _payload(pg_store, rec["approval_id"])
    assert eg.BINDINGS_KEY not in payload and payload["summary"] == "Duyệt"


@pytest.mark.asyncio
async def test_authored_bindings_never_survive_beside_real_ones(pg_store, monkeypatch, vault):
    from services.runtime import workflow as wf_mod

    with pg_store._conn() as conn:
        seed(conn)
        connect(conn, vault)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    cand = {"step_id": "reply", "server": SERVER, "tool": "reply_comment",
            "arguments": WRITE_ARGS}
    rec = await wf_mod.record_governed_approval_step(
        RUN, "approve", "lead", "Duyệt", False, None,
        {"summary": "Duyệt", eg.BINDINGS_KEY: FORGED, CANDIDATES_KEY: [cand]})
    [binding] = _payload(pg_store, rec["approval_id"])[eg.BINDINGS_KEY]
    assert binding["content_hash"] != FORGED[0]["content_hash"]


def test_binding_carries_audience_and_capped_arguments(pg_conn, vault):
    seed(pg_conn)
    connect(pg_conn, vault)
    long_text = "Ưu đãi " * 600                             # > 2000 chars
    args = {**WRITE_ARGS, "text": long_text}
    [binding] = bindings_for(pg_conn, tenant_id=TENANT, run_id=RUN, candidates=[
        {"step_id": "reply", "server": SERVER, "tool": "reply_comment", "arguments": args}])
    assert set(binding) == {"step_id", "server", "tool", "content_hash", "external_content",
                            "audience", "arguments", "arguments_truncated"}
    assert binding["audience"] == "public"                  # meta-pages reply_comment
    assert binding["arguments"]["comment_id"] == WRITE_ARGS["comment_id"]
    assert len(binding["arguments"]["text"]) == eg.ARG_STRING_CAP + 1
    assert binding["arguments_truncated"] is True
    account = bound_account(pg_conn, tenant_id=TENANT, server_key=SERVER, usage_id="reply",
                            run_id=RUN)
    assert account["account_ref"] == ACCOUNT
    # the hash is over the FULL arguments (+ the connection), never the display copy
    assert binding["content_hash"] == eg.egress_content_hash(SERVER, "reply_comment", args,
                                                             account)
    blob = json.dumps(binding, ensure_ascii=False)
    assert "SAMPLE-T10-PAGE-TOKEN" not in blob             # no credential in the card


def test_small_arguments_are_shown_whole_and_not_flagged():
    binding = eg.approval_binding(step_id="s", server_key="v", tool_name="t",
                                  arguments={"text": "ngắn", "n": 3}, audience="direct")
    assert binding["arguments"] == {"text": "ngắn", "n": 3}
    assert binding["arguments_truncated"] is False and binding["audience"] == "direct"
    assert "audience" not in eg.approval_binding(step_id="s", server_key="v", tool_name="t",
                                                 arguments={})


def test_an_oversized_binding_omits_arguments_but_says_so():
    huge = {f"k{i}": "x" * 1999 for i in range(40)}
    binding = eg.approval_binding(step_id="s", server_key="v", tool_name="t", arguments=huge)
    assert "arguments" not in binding and binding["arguments_truncated"] is True
    assert binding["content_hash"] == eg.egress_content_hash("v", "t", huge)


@pytest.mark.asyncio
async def test_a_rebind_after_approval_is_content_changed(pg_store, vault, wire):
    with pg_store._conn() as conn:
        seed(conn)
        connect(conn, vault)
        approve(conn, arguments=WRITE_ARGS)                 # bound to connection #1
        other, _ = vstore.upsert_connection(
            conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER,
            account={"account_ref": "2000300040005000", "account_kind": "page",
                     "display_name": "Trang khác", "access_token": "SAMPLE-T13-OTHER-TOKEN",
                     "refresh_token": None, "expires_in": None, "scopes": []},
            label="Trang khác", consent_text_version="vendor-oauth-consent-v1", actor=OWNER)
        conn.commit()
        mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WORKFLOW,
                           usage_id="reply", server_key=SERVER, credential_id=other,
                           actor=OWNER)
    with pytest.raises(mcp_call_mod.McpCallActivityError, match="content_changed"):
        await mcp_call_mod.mcp_call(
            ctx(pg_store, vault), run_id=RUN, step_id="reply", server=SERVER,
            tool="reply_comment", arguments=dict(WRITE_ARGS), idempotency="run_step",
            compiled_effects="write")
    assert wire.calls == []
