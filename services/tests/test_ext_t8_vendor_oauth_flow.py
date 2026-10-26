"""External MCP gateway T-8 — the generic vendor "Kết nối" flow (spec mcp-external-gateway
R-5/R-13): state + PKCE, callback stash, single-use owner-bound completion, one credential
row per vendor account, reconnect = rotate in place, refresh job (fake clock), disconnect,
static system token, and the PAT surfaces refusing vendor rows.

Real PostgreSQL clone, real DDL + writers, the in-memory vault double (production
``service_read_denied`` policy). The only stand-in is the hidden-tool caller (the external
gateway's admin route — T-10 wires the real one); it records what it was asked.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.migrations.mcp_credentials import apply_postgres as apply_credentials
from services.runtime.migrations.vendor_oauth import apply_postgres as apply_oauth
from services.runtime.migrations.vendor_profiles import apply_postgres as apply_profiles
from services.runtime.migrations.worker_service_grants import apply_postgres as apply_grants
from services.runtime.tools import vendor_oauth as vo
from services.runtime.tools import vendor_oauth_ops as ops
from services.runtime.tools import vendor_oauth_store as vstore
from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

TENANT = "fptshop"
OWNER = "owner.vendor"
OTHER = "someone.else"
PORTAL = "https://portal.example.test"
ACCESS = "SAMPLE-T8-ACCESS-aaaa1111"
ACCESS_2 = "SAMPLE-T8-ACCESS-bbbb2222"
REFRESH = "SAMPLE-T8-REFRESH-cccc3333"
REFRESH_2 = "SAMPLE-T8-REFRESH-dddd4444"
CODE = "SAMPLE-T8-CODE-eeee5555"
SYSTEM_TOKEN = "SAMPLE-T8-SYSTEM-ffff6666"
SECRETS = (ACCESS, ACCESS_2, REFRESH, REFRESH_2, CODE, SYSTEM_TOKEN)


class Caller:
    """Stand-in for the external gateway's admin route (records every hidden-tool call)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict, str | None]] = []
        self.headers: list[str | None] = []  # the token header each call named
        self.answers: dict[str, object] = {}

    async def __call__(self, tool, arguments, *, secret=None, secret_header=None):
        self.calls.append((tool, dict(arguments), secret))
        self.headers.append(secret_header)
        answer = self.answers.get(tool)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(arguments)
        if answer is not None:
            return answer
        if tool == "oauth_authorize_url":
            return {"authorize_url": f"https://vendor.example.test/auth?state={arguments['state']}",
                    "pkce": "code_challenge" in arguments, "callback_params": []}
        raise AssertionError(f"unexpected tool {tool}")


def _account(ref="4400123", *, access=ACCESS, refresh=REFRESH, expires_in=90000, kind="oa"):
    return {"account_ref": ref, "account_kind": kind, "display_name": "OA test",
            "access_token": access, "refresh_token": refresh, "expires_in": expires_in,
            "refresh_expires_in": 7776000, "scopes": ["send", "user"]}


def _seed(conn) -> None:
    from pathlib import Path

    apply_hub(conn)
    apply_grants(conn)
    apply_credentials(conn)
    apply_profiles(conn)
    apply_oauth(conn)
    apply_oauth(conn)  # idempotent
    from services.runtime.tools.vendor_profiles import seed_profiles

    root = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "vendor_profiles"
    seed_profiles(conn, root)
    with conn.cursor() as cur:
        for key in ("zalo-oa", "meta-whatsapp", "meta-pages"):
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
                " token_strategy, delegation_level, timeout_s, credential_headers, zone) "
                "VALUES (%s, %s, %s, %s, 'http://agentos-mcp-ext.agentos-external.svc.cluster."
                "local/mcp', 'skill_owner_secret', 'L0', 30, %s::jsonb, 'external')",
                (f"mcps_{key}", TENANT, key, key, json.dumps({"X-Vendor-Token": "secret"})))
    conn.commit()


@pytest.fixture
def db(pg_conn):
    _seed(pg_conn)
    return pg_conn


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _run(coro):
    return asyncio.run(coro)


def _start(db, vault, caller, *, key="zalo-oa", owner=OWNER):
    out = _run(vo.start_connect(db, vault, tenant_id=TENANT, owner_sub=owner, server_key=key,
                                environment="ci", portal_base=PORTAL,
                                consent_text_version=vo.CONSENT_TEXT_VERSION,
                                label="OA chính", caller=caller))
    state = caller.calls[-1][1]["state"]
    return out, state


def _connect(db, vault, caller, *, account=None, key="zalo-oa"):
    caller.answers["oauth_exchange_code"] = {"server_key": key,
                                             "accounts": [account or _account()]}
    _, state = _start(db, vault, caller, key=key)
    assert vo.stash_callback(db, vault, server_key=key, state=state, code=CODE,
                             callback={"code": CODE, "state": state, "oa_id": "4400123"}) == \
        "pending"
    return _run(vo.complete_connect(db, vault, server_key=key, owner_sub=OWNER, state=state,
                                    caller=caller)), state


def _rows(db, sql, params=()):
    with db.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


# ── start ────────────────────────────────────────────────────────────────────


def test_start_stores_only_the_state_hash_and_a_vaulted_pkce_verifier(db, vault):
    caller = Caller()
    out, state = _start(db, vault, caller)
    tool, args, secret = caller.calls[0]
    assert tool == "oauth_authorize_url" and secret is None
    assert args["redirect_uri"] == \
        f"{PORTAL}/api/integrations/vendor-oauth/zalo-oa/callback"
    assert len(args["code_challenge"]) == 43  # S256, base64url without padding
    assert out == {"authorize_url": f"https://vendor.example.test/auth?state={state}",
                   "expires_in": vo.STATE_TTL_S}
    [row] = _rows(db, "SELECT * FROM vendor_oauth_states")
    assert row["state_hash"] != state and state not in json.dumps(row, default=str)
    assert row["pkce"] and row["verifier_ref"].startswith(f"api_cred:{TENANT}:mcp-ext.")
    verifier = vstore.load_token(vault, tenant_id=TENANT, key=row["verifier_ref"])
    assert verifier and verifier not in json.dumps(args)  # only its challenge leaves


def test_start_without_pkce_has_no_verifier(db, vault):
    caller = Caller()
    _start(db, vault, caller, key="meta-pages")
    assert "code_challenge" not in caller.calls[0][1]
    [row] = _rows(db, "SELECT pkce, verifier_ref FROM vendor_oauth_states")
    assert row == {"pkce": False, "verifier_ref": None}


@pytest.mark.parametrize(("kwargs", "code"), [
    ({"consent_text_version": "old-version"}, "consent_required"),
    ({"server_key": "meta-whatsapp"}, "no_oauth"),
    ({"server_key": "no-such-vendor"}, "unknown_vendor"),
    ({"server_key": "tiktok-shop"}, "server_not_registered"),
    ({"portal_base": "http://portal.example.test"}, "portal_url"),
])
def test_start_refusals_write_nothing(db, vault, kwargs, code):
    caller = Caller()
    base = {"tenant_id": TENANT, "owner_sub": OWNER, "server_key": "zalo-oa",
            "environment": "ci", "portal_base": PORTAL,
            "consent_text_version": vo.CONSENT_TEXT_VERSION}
    with pytest.raises(vo.VendorOAuthRefused) as err:
        _run(vo.start_connect(db, vault, caller=caller, **{**base, **kwargs}))
    assert err.value.code == code
    assert caller.calls == [] and _rows(db, "SELECT 1 FROM vendor_oauth_states") == []


def test_start_needs_the_gateway_wiring():
    with pytest.raises(vo.VendorOAuthRefused) as err:
        vo.get_caller()
    assert err.value.code == "gateway_not_wired"


# ── callback + complete ──────────────────────────────────────────────────────


def test_connect_creates_one_owner_row_per_account_with_tokens_only_in_the_vault(db, vault):
    caller = Caller()
    rows, state = _connect(db, vault, caller)
    assert [(r["account_ref"], r["account_kind"], r["credential_kind"], r["status"],
             r["refreshable"]) for r in rows] == [("4400123", "oa", "vendor_oauth", "active", True)]
    tool, args, _ = caller.calls[-1]
    assert tool == "oauth_exchange_code" and args["code"] == CODE
    assert args["callback"] == {"oa_id": "4400123"} and len(args["code_verifier"]) == 64
    [cred] = _rows(db, "SELECT * FROM mcp_credentials")
    assert cred["owner_sub"] == OWNER and cred["consent_text_version"] == vo.CONSENT_TEXT_VERSION
    assert cred["vault_ref"] == vstore.vault_key(TENANT, cred["id"], "vendor_access")
    assert vstore.load_token(vault, tenant_id=TENANT, key=cred["vault_ref"]) == ACCESS
    assert vstore.load_token(vault, tenant_id=TENANT, key=cred["refresh_vault_ref"]) == REFRESH
    assert not any(s in json.dumps(cred, default=str) for s in SECRETS)
    [st] = _rows(db, "SELECT outcome, consumed_at FROM vendor_oauth_states")
    assert st["outcome"] == "connected" and st["consumed_at"] is not None
    # single use: the same state never completes twice
    with pytest.raises(vo.VendorOAuthRefused) as err:
        _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER, state=state,
                                 caller=caller))
    assert err.value.code == "invalid_state"


def test_another_person_cannot_spend_or_burn_the_state(db, vault):
    caller = Caller()
    caller.answers["oauth_exchange_code"] = {"server_key": "zalo-oa", "accounts": [_account()]}
    _, state = _start(db, vault, caller)
    vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=CODE, callback={})
    with pytest.raises(vo.VendorOAuthRefused):
        _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OTHER, state=state,
                                 caller=caller))
    with pytest.raises(vo.VendorOAuthRefused):  # wrong vendor in the path
        _run(vo.complete_connect(db, vault, server_key="meta-pages", owner_sub=OWNER,
                                 state=state, caller=caller))
    assert [c[0] for c in caller.calls] == ["oauth_authorize_url"]
    # the real owner still completes
    rows = _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER,
                                    state=state, caller=caller))
    assert len(rows) == 1


def test_callback_outcomes(db, vault):
    caller = Caller()
    _, state = _start(db, vault, caller)
    assert vo.stash_callback(db, vault, server_key="zalo-oa", state="x" * 10, code=CODE,
                             callback={}) == "invalid_state"
    assert vo.stash_callback(db, vault, server_key="meta-pages", state=state, code=CODE,
                             callback={}) == "invalid_state"
    assert vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=None,
                             callback={}, error="access_denied") == "denied"
    [st] = _rows(db, "SELECT outcome, consumed_at FROM vendor_oauth_states")
    assert st["outcome"] == "refused" and st["consumed_at"] is not None
    assert vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=CODE,
                             callback={}) == "invalid_state"


def test_an_expired_state_never_completes(db, vault):
    caller = Caller()
    _, state = _start(db, vault, caller)
    vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=CODE, callback={})
    with db.cursor() as cur:
        cur.execute("UPDATE vendor_oauth_states SET expires_at = NOW() - interval '1 second'")
    db.commit()
    with pytest.raises(vo.VendorOAuthRefused) as err:
        _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER, state=state,
                                 caller=caller))
    assert err.value.code == "invalid_state"
    assert [c[0] for c in caller.calls] == ["oauth_authorize_url"]


def test_a_vendor_refusal_writes_no_credential(db, vault):
    caller = Caller()
    caller.answers["oauth_exchange_code"] = RuntimeError("tool error SAMPLE-VENDOR-BODY")
    _, state = _start(db, vault, caller)
    vo.stash_callback(db, vault, server_key="zalo-oa", state=state, code=CODE, callback={})
    with pytest.raises(vo.VendorOAuthRefused) as err:
        _run(vo.complete_connect(db, vault, server_key="zalo-oa", owner_sub=OWNER, state=state,
                                 caller=caller))
    assert err.value.code == "vendor_refused" and "SAMPLE-VENDOR-BODY" not in str(err.value)
    assert _rows(db, "SELECT 1 FROM mcp_credentials") == []


def test_reconnecting_the_same_account_rotates_the_row_in_place(db, vault):
    caller = Caller()
    [first], _ = _connect(db, vault, caller)
    [again], _ = _connect(db, vault, caller, account=_account(access=ACCESS_2,
                                                              refresh=REFRESH_2))
    assert again["id"] == first["id"]
    assert len(_rows(db, "SELECT 1 FROM mcp_credentials")) == 1
    row = vstore.get_vendor_credential(db, tenant_id=TENANT, credential_id=first["id"])
    assert vstore.load_token(vault, tenant_id=TENANT, key=row["vault_ref"]) == ACCESS_2
    assert vstore.load_token(vault, tenant_id=TENANT, key=row["refresh_vault_ref"]) == REFRESH_2


def test_a_non_opaque_account_ref_is_refused(db, vault):
    caller = Caller()
    with pytest.raises(vo.VendorOAuthRefused) as err:
        _connect(db, vault, caller, account=_account(ref="0901234567 Nguyen"))
    assert err.value.code == "vendor_bad_answer"
    assert _rows(db, "SELECT 1 FROM mcp_credentials") == []


# ── refresh job (fake clock) ─────────────────────────────────────────────────


def test_refresh_due_renews_before_expiry_and_keeps_the_rotated_pair(db, vault):
    caller = Caller()
    [conn_row], _ = _connect(db, vault, caller, account=_account(expires_in=600))
    caller.answers["oauth_refresh"] = {"access_token": ACCESS_2, "refresh_token": REFRESH_2,
                                       "expires_in": 90000, "refresh_expires_in": None,
                                       "scopes": []}
    out = _run(ops.refresh_due(db, vault, caller=caller))
    assert out["outcomes"] == {"refreshed": 1} and out["failed"] == []
    tool, args, secret = caller.calls[-1]
    assert (tool, args, secret) == ("oauth_refresh", {"server_key": "zalo-oa"}, REFRESH)
    row = vstore.get_vendor_credential(db, tenant_id=TENANT, credential_id=conn_row["id"])
    assert vstore.load_token(vault, tenant_id=TENANT, key=row["vault_ref"]) == ACCESS_2
    assert vstore.load_token(vault, tenant_id=TENANT, key=row["refresh_vault_ref"]) == REFRESH_2
    assert row["expires_at"] > datetime.now(timezone.utc) + timedelta(hours=24)
    # nothing due any more inside the lead window
    assert _run(ops.refresh_due(db, vault, caller=caller))["due"] == 0


def test_refresh_due_with_a_fake_clock_and_a_failure_is_audited(db, vault):
    caller = Caller()
    [conn_row], _ = _connect(db, vault, caller)  # 25 h token
    later = datetime.now(timezone.utc) + timedelta(hours=24, minutes=45)
    caller.answers["oauth_refresh"] = RuntimeError("upstream_unauthorized")
    out = _run(ops.refresh_due(db, vault, caller=caller, now=later))
    assert out["outcomes"] == {"failed": 1}
    assert out["failed"][0]["id"] == conn_row["id"]
    events = _rows(db, "SELECT event_type, payload_json::text AS p FROM audit_events "
                       "WHERE event_type = 'mcp.credential.vendor_refresh_failed'")
    assert len(events) == 1 and not any(s in events[0]["p"] for s in SECRETS)


def test_refreshable_rows_get_no_manual_rotation_reminder(db, vault):
    from services.runtime.tools.mcp_credentials import credentials_due_for_reminder

    caller = Caller()
    _connect(db, vault, caller, account=_account(expires_in=3600))
    assert credentials_due_for_reminder(db) == []


def test_the_refresh_job_notifies_the_owner_of_a_failure(db, vault):
    from services.runtime.tools.mcp_credentials_jobs import run_vendor_refresh_job

    caller = Caller()
    _connect(db, vault, caller, account=_account(expires_in=600))
    caller.answers["oauth_refresh"] = RuntimeError("upstream_unauthorized")
    sent = []
    out = _run(run_vendor_refresh_job(
        db, vault, caller=caller, email_of=lambda u: f"{u}@example.test",
        send=lambda to, text, tenant_id: sent.append((to, text))))
    assert out["outcomes"] == {"failed": 1} and out["notified"] == {"sent": 1}
    assert "Kết nối" in sent[0][1] and not any(s in sent[0][1] for s in SECRETS)


# ── disconnect ───────────────────────────────────────────────────────────────


def _bind(db, vault, cred_id):
    with db.cursor() as cur:
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub) "
                    "VALUES ('wk_v', %s, 'NV số', %s)", (TENANT, OWNER))
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, definition_json) "
            "VALUES ('wf_v', %s, 'CSKH', 'wk_v', %s, %s::jsonb)",
            (TENANT, OWNER, json.dumps({"steps": [{
                "id": "s1", "type": "activity", "activity": "mcp_call",
                "inputs": {"step_id": "s1", "server": "zalo-oa", "tool": "get_follower",
                           "idempotency": "none", "compiled_effects": "read",
                           "arguments": {}},
                "mcp_for": {"skill_id": "zalo-follower", "skill_type": "fetch",
                            "op_id": "o1", "op_kind": "fetch"}}]})))
    db.commit()
    from services.runtime.tools.mcp_credentials import bind_credential

    bind_credential(db, vault, tenant_id=TENANT, workflow_id="wf_v", usage_id="s1",
                    server_key="zalo-oa", credential_id=cred_id, actor=OWNER)


def test_disconnect_revokes_at_the_vendor_then_locally_everything(db, vault):
    caller = Caller()
    [row], _ = _connect(db, vault, caller)
    _bind(db, vault, row["id"])
    caller.answers["oauth_revoke"] = {"revoked": True, "vendor_supported": True}
    full = vstore.get_vendor_credential(db, tenant_id=TENANT, credential_id=row["id"])
    out = _run(ops.disconnect(db, vault, tenant_id=TENANT, credential_id=row["id"],
                              actor=OWNER, caller=caller))
    assert out == {"status": "revoked", "credential_id": row["id"], "bindings_revoked": 1,
                   "vendor_revoke": "revoked"}
    assert caller.calls[-1] == ("oauth_revoke", {"server_key": "zalo-oa"}, ACCESS)
    for key in (full["vault_ref"], full["refresh_vault_ref"]):
        with pytest.raises(PermissionError):
            vstore.load_token(vault, tenant_id=TENANT, key=key)
    [b] = _rows(db, "SELECT status FROM skill_credential_bindings")
    assert b["status"] == "revoked"


def test_disconnect_still_revokes_locally_when_the_vendor_fails(db, vault):
    caller = Caller()
    [row], _ = _connect(db, vault, caller)
    caller.answers["oauth_revoke"] = RuntimeError("vendor down")
    out = _run(ops.disconnect(db, vault, tenant_id=TENANT, credential_id=row["id"],
                              actor=OWNER, caller=caller))
    assert out["vendor_revoke"] == "failed"
    assert vstore.get_vendor_credential(db, tenant_id=TENANT,
                                        credential_id=row["id"])["status"] == "revoked"


# ── static system token + PAT surfaces ───────────────────────────────────────


def test_static_token_for_a_vendor_without_oauth(db, vault):
    row = vo.store_static_token(
        db, vault, tenant_id=TENANT, owner_sub=OWNER, server_key="meta-whatsapp",
        account_ref="1098765", account_kind=None, secret=SYSTEM_TOKEN,
        expires_at=datetime.now(timezone.utc) + timedelta(days=60), label="WABA test",
        consent_text_version=vo.CONSENT_TEXT_VERSION)
    assert (row["account_kind"], row["refreshable"]) == ("waba_phone", False)
    assert vstore.load_token(vault, tenant_id=TENANT, key=row["vault_ref"]) == SYSTEM_TOKEN
    with pytest.raises(vo.VendorOAuthRefused) as err:  # an OAuth vendor takes no pasted token
        vo.store_static_token(
            db, vault, tenant_id=TENANT, owner_sub=OWNER, server_key="zalo-oa",
            account_ref="1", account_kind=None, secret=SYSTEM_TOKEN,
            expires_at=datetime.now(timezone.utc) + timedelta(days=1), label="",
            consent_text_version=vo.CONSENT_TEXT_VERSION)
    assert err.value.code == "use_oauth"


def test_the_pat_rotate_writer_refuses_a_vendor_row(db, vault):
    from services.runtime.tools.mcp_credentials import CredentialRefused, rotate_credential

    caller = Caller()
    [row], _ = _connect(db, vault, caller)
    with pytest.raises(CredentialRefused) as err:
        rotate_credential(db, vault, tenant_id=TENANT, credential_id=row["id"],
                          secret=SYSTEM_TOKEN,
                          expires_at=datetime.now(timezone.utc) + timedelta(days=5),
                          actor=OWNER)
    assert err.value.code == "vendor_connection"


def test_no_secret_in_any_table_after_the_full_life_cycle(db, vault):
    caller = Caller()
    [row], _ = _connect(db, vault, caller, account=_account(expires_in=600))
    caller.answers["oauth_refresh"] = {"access_token": ACCESS_2, "refresh_token": REFRESH_2,
                                       "expires_in": 90000, "refresh_expires_in": None,
                                       "scopes": []}
    _run(ops.refresh_due(db, vault, caller=caller))
    caller.answers["oauth_revoke"] = {"revoked": True, "vendor_supported": True}
    _run(ops.disconnect(db, vault, tenant_id=TENANT, credential_id=row["id"], actor=OWNER,
                        caller=caller))
    dump = json.dumps([_rows(db, f"SELECT * FROM {t}") for t in (
        "mcp_credentials", "vendor_oauth_states", "audit_events",
        "skill_credential_bindings")], default=str)
    for value in SECRETS:
        assert value not in dump
