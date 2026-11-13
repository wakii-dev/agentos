"""External MCP gateway T-13 (senior review) fix B — vendor OAuth plumbing.

Real PostgreSQL clone + DDL, the vault double; the hidden-tool caller is the T-8 stand-in
(``test_ext_t8_vendor_oauth_flow.Caller``), which records the token header it was told.
Red when reverted:
  * B1 refresh/revoke send a hard-coded token header →
    ``test_refresh_and_revoke_use_the_profile_token_header``,
    ``test_gateway_caller_puts_the_token_only_in_the_named_header``
  * B2 a second callback replaces the stashed code →
    ``test_a_second_callback_never_replaces_the_stashed_code``
  * B3 a rolled-back connect leaves live vault keys →
    ``test_a_connect_failing_after_the_vault_write_leaves_no_live_token``,
    ``test_a_bad_second_account_discards_the_first_accounts_new_tokens``
  * B6 every tenant's rows refreshed as the first tenant →
    ``test_refresh_tick_uses_each_tenants_own_identity``
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime.tools import vendor_oauth as vo
from services.runtime.tools import vendor_oauth_ops as ops
from services.runtime.tools import vendor_oauth_store as vstore
from services.runtime.tools import vendor_oauth_worker as vw
from services.tests import test_ext_t8_vendor_oauth_flow as flow

TENANT, OWNER = flow.TENANT, flow.OWNER
HEADER = "X-Sample-Vendor-Access"
CODE_2 = "SAMPLE-T13-CODE-attacker-9999"


@pytest.fixture
def db(pg_conn):
    flow._seed(pg_conn)
    return pg_conn


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _run(coro):
    return asyncio.run(coro)


def _set_header(db, server_key: str, header: str) -> None:
    with db.cursor() as cur:
        cur.execute("UPDATE vendor_profiles SET profile = jsonb_set(profile, "
                    "'{auth,token_header}', to_jsonb(%s::text)) WHERE server_key = %s",
                    (header, server_key))
        assert cur.rowcount == 1
    db.commit()


# ── B1: the profile's token header ───────────────────────────────────────────


def test_refresh_and_revoke_use_the_profile_token_header(db, vault):
    _set_header(db, "zalo-oa", HEADER)
    caller = flow.Caller()
    [row], _ = flow._connect(db, vault, caller, account=flow._account(expires_in=600))
    caller.answers["oauth_refresh"] = {"access_token": flow.ACCESS_2, "expires_in": 90000,
                                       "scopes": []}
    assert _run(ops.refresh_due(db, vault, caller=caller))["outcomes"] == {"refreshed": 1}
    assert caller.calls[-1][0] == "oauth_refresh" and caller.headers[-1] == HEADER
    caller.answers["oauth_revoke"] = {"revoked": True, "vendor_supported": True}
    _run(ops.disconnect(db, vault, tenant_id=TENANT, credential_id=row["id"], actor=OWNER,
                        caller=caller))
    assert caller.calls[-1][0] == "oauth_revoke" and caller.headers[-1] == HEADER


def test_gateway_caller_puts_the_token_only_in_the_named_header(monkeypatch):
    from services.runtime.tools import mcp_wire

    seen: list[dict | None] = []

    async def _call_tool(endpoint, name, arguments, *, token, timeout_s, repeatable,
                         extra_headers=None):
        seen.append(extra_headers)
        return {"ok": True}

    monkeypatch.setattr(mcp_wire, "call_tool", _call_tool)
    call = ops.gateway_caller("http://gw.example.test/mcp", "SAMPLE-ADMIN-BEARER")
    _run(call("oauth_refresh", {"server_key": "zalo-oa"}, secret="SAMPLE-RT",
              secret_header=HEADER))
    assert seen == [{HEADER: "SAMPLE-RT"}]
    with pytest.raises(vo.VendorOAuthRefused, match="token_header"):
        _run(call("oauth_refresh", {"server_key": "zalo-oa"}, secret="SAMPLE-RT"))
    assert len(seen) == 1  # refused before the dial


# ── B2: one stash per state ──────────────────────────────────────────────────


def test_a_second_callback_never_replaces_the_stashed_code(db, vault):
    caller = flow.Caller()
    caller.answers["oauth_exchange_code"] = {"server_key": "zalo-oa",
                                             "accounts": [flow._account()]}
    _, state = flow._start(db, vault, caller)
    assert vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=flow.CODE,
                             callback={"oa_id": "4400123"}) == "pending"
    assert vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=CODE_2,
                             callback={"oa_id": "6600999"}) == "invalid_state"
    # a denial after the stash does not burn the owner's pending state either
    assert vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=None,
                             callback={}, error="access_denied") == "invalid_state"
    _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER, state=state,
                             caller=caller))
    tool, args, _ = caller.calls[-1]
    assert tool == "oauth_exchange_code"
    assert (args["code"], args["callback"]) == (flow.CODE, {"oa_id": "4400123"})


# ── B3: no live token outlives a rolled-back connect ─────────────────────────


def _record_puts(monkeypatch) -> list[str]:
    keys: list[str] = []
    real = vstore.put_token

    def _put(vault, **kw):
        keys.append(real(vault, **kw))
        return keys[-1]

    monkeypatch.setattr(vstore, "put_token", _put)
    return keys


def _live(vault, key: str) -> bool:
    try:
        return vstore.load_token(vault, tenant_id=TENANT, key=key) is not None
    except PermissionError:
        return False


def test_a_connect_failing_after_the_vault_write_leaves_no_live_token(db, vault,
                                                                       monkeypatch):
    import psycopg

    keys = _record_puts(monkeypatch)

    def _boom(*_a, **_kw):
        raise psycopg.errors.InternalError("SAMPLE fault after the vault write")

    monkeypatch.setattr(vstore, "_audit", _boom)
    with pytest.raises(psycopg.errors.InternalError):
        flow._connect(db, vault, flow.Caller())
    assert len(keys) == 2 and not any(_live(vault, k) for k in keys)
    assert flow._rows(db, "SELECT id FROM mcp_credentials") == []


def test_a_bad_second_account_discards_the_first_accounts_new_tokens(db, vault,
                                                                      monkeypatch):
    keys = _record_puts(monkeypatch)
    bad = {**flow._account("4400999"), "account_ref": "not an opaque id"}
    caller = flow.Caller()
    caller.answers["oauth_exchange_code"] = {"server_key": "zalo-oa",
                                             "accounts": [flow._account(), bad]}
    _, state = flow._start(db, vault, caller)
    vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=flow.CODE,
                      callback={})
    with pytest.raises(vo.VendorOAuthRefused, match="vendor_bad_answer"):
        _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER,
                                 state=state, caller=caller))
    assert len(keys) == 2 and not any(_live(vault, k) for k in keys)
    assert flow._rows(db, "SELECT id FROM mcp_credentials") == []


def test_a_failed_reconnect_keeps_the_existing_rows_tokens(db, vault, monkeypatch):
    [row], _ = flow._connect(db, vault, flow.Caller())
    full = vstore.get_vendor_credential(db, tenant_id=TENANT, credential_id=row["id"])
    bad = {**flow._account("4400999"), "account_ref": "not an opaque id"}
    caller = flow.Caller()
    caller.answers["oauth_exchange_code"] = {"server_key": "zalo-oa",
                                             "accounts": [flow._account(), bad]}
    _, state = flow._start(db, vault, caller)
    vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=flow.CODE,
                      callback={})
    with pytest.raises(vo.VendorOAuthRefused):
        _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER,
                                 state=state, caller=caller))
    assert _live(vault, full["vault_ref"]) and _live(vault, full["refresh_vault_ref"])


# ── B6: one identity per tenant ──────────────────────────────────────────────


def test_refresh_tick_uses_each_tenants_own_identity(db, vault):
    other = "longchau"
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers, zone) "
            "VALUES ('mcps_lc_zalo', %s, 'zalo-oa', 'zalo-oa', 'http://agentos-mcp-ext."
            "agentos-external.svc.cluster.local/mcp', 'skill_owner_secret', 'L0', 30, "
            "%s::jsonb, 'external')", (other, json.dumps({"X-Vendor-Token": "secret"})))
    db.commit()
    flow._connect(db, vault, flow.Caller(), account=flow._account(expires_in=600))
    for tenant in (other,):
        vstore.upsert_connection(db, vault, tenant_id=tenant, owner_sub=OWNER,
                                 server_key="zalo-oa", account=flow._account(expires_in=600),
                                 label="", consent_text_version=vo.CONSENT_TEXT_VERSION,
                                 actor=OWNER)
    db.commit()
    callers: dict[str, flow.Caller] = {}

    def factory(tenant: str) -> flow.Caller:
        assert tenant not in callers, "one identity per tenant per tick"
        callers[tenant] = flow.Caller()
        callers[tenant].answers["oauth_refresh"] = {"access_token": flow.ACCESS_2,
                                                    "expires_in": 90000, "scopes": []}
        return callers[tenant]

    out = _run(vw.refresh_tick(db, vault, caller_factory=factory))
    assert out["outcomes"] == {"refreshed": 2}
    assert sorted(callers) == sorted([TENANT, other])
    assert all(len(c.calls) == 1 for c in callers.values())
