"""#2302 G8 fix7 F-120 — ``upstream_code`` through the REAL activity and hub path, PG-free.

F-101 lives only if the system's bounded business code (``PISCoreAPI:00404``) passes every
hop: aegis hook → the hub's ``except`` chain (``mask_content_echo`` → ``scrub_secrets`` →
``refused_by_system`` → ``refused_for_item_actor`` → ``stale_sign_in_refusal``) → the
``mcp_call`` activity's ``McpCallActivityError`` → Temporal (deployment codec) →
``item_error_fields``. ``test_ams_2302_inc121_pis_403`` pins each hop alone; here one call runs
them in order: the real ``mcp_call`` activity, the real ``call_tool`` / ``_dial`` /
``tool_output`` / ``tool_error_hook``, the real AD-34 file path (``resolve_file_inputs``) and
the real except chain. Doubles: only the PG reads (tool policy, usage strategy, zone, gating
approval, acting identity, the ledger, the file's object-store read and its audit row), the
credential (a fixed identity) and the socket (``mcp_wire.call_tool`` hands the upstream's
``isError`` answer to the real ``tool_output``). The echoed-file fixture sits exactly at the
256-character threshold of ``_CONTENT_ECHO`` after the hook's 300-character cut; the spy
``masked == [True]`` turns the test red, not silently green, if that window moves. Red when
reverted:

* ``upstream_code=`` dropped where the activity raises → every test here
* ``mask_content_echo`` drops it (the upstream quoted the attached file) → ``…_echoed_file…``
* ``scrub_secrets`` drops it (the upstream quoted the bearer) → ``…_echoed_token…``

The step error never carries the system's text: ``report[].error`` is the #2082 sentence.
"""
from __future__ import annotations

import asyncio
import base64
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from temporalio.api.failure.v1 import Failure

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.activities.mcp_call import McpCallActivityError
from services.runtime.perf.payload_codec import build_data_converter
from services.runtime.tools import (
    mcp_approval_audit, mcp_client_hub, mcp_credential_gate, mcp_credentials_call,
    mcp_external_call, mcp_file_input, mcp_person_pat, mcp_wire,
)
from services.runtime.tools.mcp_client_hub import CallIdentity
from services.runtime.tools.mcp_item_actor_sso import ITEM_ACTOR_SSO
from services.runtime.tools.mcp_policy import McpToolPolicy
from services.runtime.workflow_step_policy import item_error_fields

PIS = "PISCoreAPI:00404"
SAID = "Không tìm thấy thông tin Giao dịch (mẫu)"
MONITOR = "monitor.mau01@mock.example"
TOKEN = "tok-mau-bi-mat-1"
BODY = bytes(range(256)) * 2  # the attached file's bytes
CONTENT = base64.b64encode(BODY).decode("ascii")
TOOL = "getTransactionStatusByOrderCode"
WANTED = {"reason": "not_permitted", "code": "upstream_forbidden", "upstream_code": PIS}
POLICY = McpToolPolicy(
    tenant_id="fptshop", server_key="ict-pis-read", tool_name=TOOL,
    base_url="http://ict-pis-read.mock.example/mcp/ict-pis-read", token_strategy=ITEM_ACTOR_SSO,
    timeout_s=5, input_schema={"type": "object", "properties": {
        "order_code": {"type": "string"},
        "img": {"type": "string", "format": mcp_file_input.CONTENT_FORMAT,
                mcp_file_input.MAX_BYTES_KEY: 4096}}},
    output_schema={}, effects="read", delegation_level="L1", tool_delegation_level="L1",
    idempotency="run_step", policy_revision="mau", transport="aegis")


class _Ledger:
    """The activity's store, in memory: every claim is fresh, every write is kept."""

    def __init__(self) -> None:
        self.writes: list[tuple] = []

    @contextmanager
    def _conn(self):
        yield SimpleNamespace(commit=lambda: None)

    def _fetchone(self, conn, sql, params):
        return {"idempotency_key": params[0]}

    def _exec(self, conn, sql, params):
        self.writes.append(params)

    @staticmethod
    def _json(value):
        return json.dumps(value, ensure_ascii=False)


@pytest.fixture()  # not autouse: the plain runner (compare_tests) resolves named fixtures only
def upstream(monkeypatch):
    """``answers[0](wire_arguments) -> body`` is what the system answers (HTTP 403)."""
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, **kw: "pis")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda conn, **kw: "Hệ thống PIS (mẫu)")
    monkeypatch.setattr(mcp_client_hub, "resolve_tool_policy", lambda conn, **kw: POLICY)
    monkeypatch.setattr(mcp_client_hub, "with_usage_strategy", lambda conn, policy, **kw: policy)

    async def identity(policy, **kw):
        return CallIdentity(kind="user", sub=MONITOR, token=TOKEN)

    monkeypatch.setattr(mcp_client_hub, "_resolve_token", identity)
    # AD-34 runs for real (declared file field → base64 on a copy); only its store doors are doubled
    monkeypatch.setattr(mcp_file_input, "_read", lambda conn, ref, schema, policy, run_id: BODY)
    monkeypatch.setattr(mcp_file_input, "_audit", lambda conn, policy, **kw: None)
    answers: list = []

    async def wire(endpoint, name, arguments, *, tool_error, **kw):
        text = "call failed, status: 403, response: " + json.dumps(
            answers[0](arguments), ensure_ascii=False, separators=(",", ":"))
        return mcp_wire.tool_output({"isError": True, "content": [{"type": "text", "text": text}]},
                                    qualified=name, tool_error=tool_error)

    monkeypatch.setattr(mcp_wire, "call_tool", wire)
    monkeypatch.setattr(mcp_external_call, "zone_lookup", lambda conn, tenant: {}.get)
    monkeypatch.setattr(mcp_approval_audit, "gating_approval", lambda conn, **kw: {})
    monkeypatch.setattr(mcp_credential_gate, "acting_identity",
                        lambda conn, **kw: {"acting_as": MONITOR, "token_strategy": ITEM_ACTOR_SSO})
    monkeypatch.setattr(mcp_call_mod, "activity_audit", lambda *a, **kw: None)
    return answers


def _rewrites(monkeypatch, module, name: str) -> list[bool]:
    """Spy on one rewrite of the hub's except chain: ``True`` per call that built a new error."""
    real, seen = getattr(module, name), []

    def spy(exc, *args):
        out = real(exc, *args)
        seen.append(out is not exc)
        return out

    monkeypatch.setattr(module, name, spy)
    return seen


def _step_error(answers, answer, arguments) -> McpCallActivityError:
    answers.append(answer)
    ctx = {"store": _Ledger(), "run_id": "run_mau_1", "initiator": MONITOR,
           "vars": {"chain": "fptshop"}, "principal_token": "tok-mau-chay-1", "vault": object()}
    with pytest.raises(McpCallActivityError) as err:
        asyncio.run(mcp_call_mod.mcp_call(
            ctx, run_id="run_mau_1", step_id="s04a_get_transaction_status_by_order_code[0]",
            server="ict-pis-read", tool=TOOL, arguments=arguments, compiled_effects="read",
            _item_actor_sub=MONITOR))
    return err.value


def _across_temporal(err: McpCallActivityError):
    """The activity failure as the workflow sees it: encoded on the worker with the deployment
    codec, wrapped as Temporal wraps an activity failure, decoded on the workflow side."""
    async def cross():
        conv = build_data_converter()
        inner, outer = Failure(), Failure(message="Activity task failed")
        await conv.encode_failure(err, inner)
        outer.activity_failure_info.activity_type.name = "mcp_call"
        outer.cause.CopyFrom(inner)
        return await conv.decode_failure(outer)

    return asyncio.run(cross())


def _holds(err: McpCallActivityError, *never: str) -> None:
    back = _across_temporal(err)
    assert item_error_fields(back) == WANTED
    assert err.non_retryable  # the #2082 refusal is final: Temporal does not re-run it
    for shown in (str(err), str(back), str(back.cause)):
        assert "PISCoreAPI" not in shown and SAID not in shown  # the system's text: never
        assert all(value not in shown for value in never)


def test_the_activity_raise_carries_the_code_across_temporal(upstream):
    err = _step_error(upstream, lambda wire: {"error": {"code": PIS, "message": SAID}},
                      {"order_code": "SO-MAU-01"})
    _holds(err)


def test_the_hub_masks_an_echoed_file_and_keeps_the_code(upstream, monkeypatch):
    masked = _rewrites(monkeypatch, mcp_client_hub, "mask_content_echo")
    # the upstream quotes the file it was sent (first field), its code after it
    err = _step_error(upstream, lambda wire: {"img": wire["img"],
                                              "error": {"code": PIS, "message": SAID}},
                      {"order_code": "SO-MAU-01", "img": "ref-anh-mau-1"})
    assert masked == [True]  # the echo branch ran: a rewritten error went on down the chain
    _holds(err, CONTENT[:64], mcp_file_input.CONTENT_MASK)


def test_the_hub_scrubs_an_echoed_token_and_keeps_the_code(upstream, monkeypatch):
    scrubbed = _rewrites(monkeypatch, mcp_credentials_call, "scrub_secrets")
    err = _step_error(upstream, lambda wire: {"error": {"code": PIS,
                                                        "message": f"Bearer {TOKEN} — {SAID}"}},
                      {"order_code": "SO-MAU-01"})
    assert scrubbed == [True]
    _holds(err, TOKEN)
