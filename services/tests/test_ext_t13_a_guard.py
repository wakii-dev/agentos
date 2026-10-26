"""mcp-external-gateway T-13 A4/A5/A6/A8 — the egress guard gets the facts it needs.

* A4: the profile tool's ``recipient_arg`` reaches ``EgressRequest.recipient_args`` (a
  direct message may carry its recipient's own number); none ⇒ unchanged (any id blocks).
* A5: a phone/ID passed as a JSON NUMBER is scanned by the redactor.
* A6: the write step's effective level (``mcp_gate.mcp_step_levels``) feeds the guard; the
  stricter of step/tool wins; no step level ⇒ ``""`` (L3).
* A8: an external vendor token travels on the profile's ``token_header`` only; a server
  whose ``credential_headers`` names the account header is refused before the vault read.

Red when reverted:
  * ``recipient_args=`` in ``guard_write`` → ``test_recipient_arg_reaches_the_guard``
  * the int/float branch of ``_strings`` → ``test_a_phone_number_as_json_number_is_blocked``
  * ``delegation_level=_step_level(...)`` → ``test_egress_context_carries_the_step_level``
  * ``vendor_token_header`` → ``test_account_header_in_credential_headers_is_refused``
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import mcp_egress_bindings, mcp_external_call
from services.runtime.tools import mcp_egress_guard as eg
from services.runtime.tools.mcp_credentials_resolve import (
    CredentialUnavailable, vendor_token_header,
)
from services.runtime.tools.mcp_external_call import EgressContext, guard_write

from ._ext_t10_support import (  # noqa: F401 - pytest fixtures
    RUN, SERVER, TENANT, connect, ctx, seed, vault, wire,
)

#: A synthetic vendor profile (not a shipped one): one direct-message tool.
PROFILE = {"auth": {"token_header": "X-Vendor-Token", "account_header": "X-Vendor-Account"},
           "tools": {"send_dm": {"audience": "direct", "recipient_arg": "user_id",
                                 "egress_classes": ["marketing_public"]},
                     "send_dm_norecipient": {"audience": "direct"}}}


def _policy(tool: str, level: str = "L1") -> SimpleNamespace:
    return SimpleNamespace(is_write=True, server_key="acme-dm", tool_name=tool,
                           tenant_id=TENANT, delegation_level=level)


@pytest.fixture
def captured(monkeypatch):
    seen: list[eg.EgressRequest] = []

    def _enforce(conn, request, *, audit):
        seen.append(request)
        return eg.EgressDecision(content_hash="h", approval_id=None, approved_by=None,
                                 guard_checked=False, audit_fields={})

    monkeypatch.setattr(eg, "enforce_egress", _enforce)
    monkeypatch.setattr(mcp_external_call, "_profile", lambda conn, key: PROFILE)
    monkeypatch.setattr(mcp_egress_bindings, "bound_account",
                        lambda conn, **kw: {"credential_id": kw.get("credential_id"),
                                            "account_ref": "SAMPLE-ACC"})
    return seen


def _ctx(level: str = "") -> EgressContext:
    return EgressContext(run_id=RUN, step_id="send", data_classes=("marketing_public",),
                         delegation_level=level, audit=lambda *_: None)


def test_recipient_arg_reaches_the_guard(captured):
    guard_write(None, _policy("send_dm"), {"user_id": "84901234567", "text": "Chào"},
                egress=_ctx(), requester="u")
    assert captured[-1].recipient_args == ("user_id",)
    guard_write(None, _policy("send_dm_norecipient"), {"user_id": "1"}, egress=_ctx(),
                requester="u")
    assert captured[-1].recipient_args == ()                 # fail-closed: unchanged


def test_identity_credential_is_hashed_as_the_account(captured):
    ident = SimpleNamespace(credential_id="cred-1")
    guard_write(None, _policy("send_dm"), {"user_id": "1"}, egress=_ctx(), requester="u",
                identity=ident)
    assert captured[-1].account == {"credential_id": "cred-1", "account_ref": "SAMPLE-ACC"}


def test_step_level_is_used_and_the_stricter_wins(captured):
    guard_write(None, _policy("send_dm", level="L1"), {}, egress=_ctx("L4"), requester="u")
    assert captured[-1].delegation_level == "L4"
    guard_write(None, _policy("send_dm", level="L4"), {}, egress=_ctx("L2"), requester="u")
    assert captured[-1].delegation_level == "L4"
    guard_write(None, _policy("send_dm", level="L1"), {}, egress=_ctx(""), requester="u")
    assert captured[-1].delegation_level == ""               # unresolved ⇒ L3 in the guard
    assert eg.needs_approval(eg.EgressRequest(
        tenant_id=TENANT, server_key="s", tool_name="t", arguments={},
        policy=eg.ToolEgressPolicy(audience="none"), data_classes=(), delegation_level=""))


def test_egress_context_carries_the_step_level(pg_conn):
    import copy

    from ._ext_t10_support import DEFINITION

    definition = copy.deepcopy(DEFINITION)
    definition["steps"][2]["mcp_for"]["skill_type"] = "action"   # a valid write binding
    seed(pg_conn, definition=definition)
    egress = mcp_external_call.egress_context_for(pg_conn, tenant_id=TENANT, run_id=RUN,
                                                  step_id="reply", audit=lambda *_: None)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT delegation_level FROM mcp_server_tools WHERE tool_name = "
                    "'reply_comment'")
        declared = cur.fetchone()["delegation_level"]
    assert egress.delegation_level.startswith("L")
    assert int(egress.delegation_level[1]) >= int(declared[1])  # effective ≥ declared


def test_an_unresolvable_step_level_is_empty_so_the_guard_reads_l3(pg_conn):
    seed(pg_conn)                     # the shared fixture binds the write to a 'fetch' skill
    egress = mcp_external_call.egress_context_for(pg_conn, tenant_id=TENANT, run_id=RUN,
                                                  step_id="reply", audit=lambda *_: None)
    assert egress.delegation_level == ""


def test_a_phone_number_as_json_number_is_blocked():
    strings: list[str] = []
    eg._strings({"a": 84901234567, "b": 1.5, "c": True, "d": [7]}, strings)
    assert strings == ["84901234567", "1.5", "7"]           # bool is not content
    req = eg.EgressRequest(
        tenant_id=TENANT, server_key="meta-pages", tool_name="reply_comment",
        arguments={"comment_id": "C-1", "text": "Cảm ơn anh chị", "ref": 84912345678},
        policy=eg.ToolEgressPolicy(audience="public"), data_classes=("marketing_public",))
    with pytest.raises(eg.EgressBlocked) as exc:
        eg._check_identifiers(req)
    assert (exc.value.stage, exc.value.reason) == ("redactor", "personal_identifier")


def test_vendor_token_header_rules():
    auth = {"token_header": "X-Vendor-Token", "account_header": "X-Vendor-Account"}
    assert vendor_token_header({"X-Vendor-Token": "secret"}, auth, server_key="v") \
        == "X-Vendor-Token"
    for spec in ({"X-Vendor-Token": "secret", "x-vendor-account": "secret"},  # account named
                 {"X-Other": "secret"},                                         # token not allowed
                 ):
        with pytest.raises(CredentialUnavailable):
            vendor_token_header(spec, auth, server_key="v")
    with pytest.raises(CredentialUnavailable):                                # no token_header
        vendor_token_header({"X-Vendor-Token": "secret"}, {}, server_key="v")


@pytest.mark.asyncio
async def test_account_header_in_credential_headers_is_refused(pg_store, vault, wire):
    import json

    with pg_store._conn() as conn:
        seed(conn)
        connect(conn, vault)
        with conn.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET credential_headers = %s::jsonb "
                        "WHERE server_key = %s",
                        (json.dumps({"X-Vendor-Token": "secret",
                                     "X-Vendor-Account": "secret"}), SERVER))
        conn.commit()
    with pytest.raises(mcp_call_mod.McpCallActivityError) as exc:
        await mcp_call_mod.mcp_call(
            ctx(pg_store, vault), run_id=RUN, step_id="read", server=SERVER,
            tool="list_comments", arguments={"post_id": "P-1"}, idempotency="none",
            compiled_effects="read")
    assert exc.value.reason == "policy" and wire.calls == []


@pytest.mark.asyncio
async def test_the_token_travels_only_on_the_token_header(pg_store, vault, wire):
    from ._ext_t10_support import ACCOUNT, VENDOR_TOKEN

    with pg_store._conn() as conn:
        seed(conn)
        connect(conn, vault)
    await mcp_call_mod.mcp_call(
        ctx(pg_store, vault), run_id=RUN, step_id="read", server=SERVER,
        tool="list_comments", arguments={"post_id": "P-1"}, idempotency="none",
        compiled_effects="read")
    headers = wire.calls[0]["headers"]
    assert [k for k, v in headers.items() if v == VENDOR_TOKEN] == ["X-Vendor-Token"]
    assert headers["X-Vendor-Account"] == ACCOUNT
