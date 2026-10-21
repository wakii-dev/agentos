"""BYOT O-5/O-6 — the audit answer, the scheduled-run identity, and the admin door.

Three slices that complete the two outcomes end-to-end:

* **audit** — every tool invocation records WHICH identity reached the company system
  (``tool_invocations.identity_kind`` / ``identity_sub`` + the audit payload). Without
  it "who did this run as?" is unanswerable after the fact, which is the whole point
  of licensing a service identity.
* **scheduled runs** — a cron firing has no human present, so its BYOT identity is the
  person who armed the schedule (``workflow_schedules.created_by``). ``workflow.py`` is
  at its size ceiling, so the logic lives in ``session_runner_gate`` and is tested here
  directly.
* **admin API** — grant / revoke / review, gated on ``workers.admin``.

Real PostgreSQL throughout. Red when reverted: drop the ``_finish`` identity columns,
the schedule lookup, or the route's validation and the matching test fails.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.migrations.worker_service_grants import (
    TABLE_SERVICE_GRANTS,
    apply_postgres,
)
from services.runtime.session_runner_gate import (
    RUN_ACTOR_INPUT_KEY,
    schedule_run_actor,
    stamp_schedule_actor,
)
from services.runtime.tools import http_gateway, mcp_policy
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
ALICE = "finance.lead"
ADMIN = "platform.admin"
ACCOUNTABLE = "finance.tax_lead"
IN_SCHEMA = '{"type":"object","required":["pair"],"properties":{"pair":{"type":"string"}}}'
OUT_SCHEMA = '{"type":"object","required":["rate"],"properties":{"rate":{"type":"number"}}}'


# ── audit: which identity reached the company system ─────────────────────────

@pytest.fixture
def audit_store(pg_store):
    """Hub tables + grants table + one READ tool on a ``client_credentials`` server."""
    with pg_store._conn() as conn:
        apply_to(conn)
        apply_postgres(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                " token_strategy, delegation_level, timeout_s) "
                "VALUES ('mcps_fx', %s, 'fxrates', 'http://fx.svc:8000', "
                " 'client_credentials', 'L1', 30)", (TENANT,))
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                " input_schema, output_schema, effects, delegation_level, idempotency) "
                "VALUES ('mcpt_fx', %s, 'fxrates', 'rate_lookup', %s::jsonb, "
                " %s::jsonb, 'read', 'L1', 'none')", (TENANT, IN_SCHEMA, OUT_SCHEMA))
            cur.execute(
                f"INSERT INTO {TABLE_SERVICE_GRANTS} (id, tenant_id, worker_id, "
                f" server_key, tool_name, effects, accountable_sub, granted_by, "
                f" expires_at) VALUES ('wsg_live', %s, 'an_do_gia', 'fxrates', "
                f" 'rate_lookup', 'read', %s, %s, NOW() + interval '7 days')",
                (TENANT, ACCOUNTABLE, ADMIN))
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_store


@pytest.fixture
def gateway(monkeypatch):
    async def _fake(client, method, url, **kwargs):
        return HttpFetchResult(status_code=200, body=b'{"rate": 25400.5}')

    monkeypatch.setattr(http_gateway, "fetch", _fake)


class _Vault:
    def get(self, key, *, tenant_id=None, caller_kind="human",
            caller_worker_id=None, **_kw):
        return b"service-secret"


def _ledger(store, key: str) -> dict:
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT identity_kind, identity_sub, status FROM tool_invocations "
                  "WHERE idempotency_key = %s", (key,))
    return dict(row)


def _audit_payloads(store, event_type: str) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(
            conn, "SELECT payload_json FROM audit_events WHERE event_type = %s",
            (event_type,))
    return [dict(r)["payload_json"] for r in rows]


@pytest.mark.asyncio
async def test_audit_records_the_service_identity(audit_store, gateway):
    """A licensed call is attributable: ``service`` + the ACCOUNTABLE human + the
    grant id — recorded on the ledger row AND in the audit event."""
    out = await mcp_call_mod.mcp_call(
        {"store": audit_store, "run_id": "run_1", "initiator": ALICE,
         "vars": {"chain": TENANT}, "vault": _Vault()},
        server="fxrates", tool="rate_lookup", arguments={"pair": "USDVND"},
        step_id="lookup", run_id="run_1", worker_id="an_do_gia")
    assert out["ok"] is True
    assert _ledger(audit_store, out["idempotency_key"]) == {
        "identity_kind": "service", "identity_sub": ACCOUNTABLE,
        "status": "succeeded"}
    payload = _audit_payloads(audit_store, "tool.call.succeeded")[0]
    assert payload["identity_kind"] == "service"
    assert payload["identity_sub"] == ACCOUNTABLE
    assert payload["service_grant_id"] == "wsg_live"
    assert payload["worker_id"] == "an_do_gia"


@pytest.mark.asyncio
async def test_audit_records_the_user_identity(audit_store, gateway):
    """BYOT: the same ledger answers ``user`` + the requesting person's subject."""
    with audit_store._conn() as conn:
        audit_store._exec(conn, "UPDATE mcp_servers SET token_strategy='user' "
                                "WHERE id='mcps_fx'")
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    out = await mcp_call_mod.mcp_call(
        {"store": audit_store, "run_id": "run_2", "initiator": ALICE,
         "vars": {"chain": TENANT}, "vault": _Vault(),
         "principal_token": "alice-token"},
        server="fxrates", tool="rate_lookup", arguments={"pair": "USDVND"},
        step_id="lookup", run_id="run_2", worker_id="an_do_gia")
    assert _ledger(audit_store, out["idempotency_key"]) == {
        "identity_kind": "user", "identity_sub": ALICE, "status": "succeeded"}


@pytest.mark.asyncio
async def test_audit_names_the_person_on_the_temporal_ctx_shape(audit_store, gateway):
    """The ledger must name WHO on the REAL run path, not only the in-process shape.

    Found by the O-6 E2E (docs/_handoff/v3-e2e-api-done.md): the activity read
    ``ctx["initiator"]``, which exists only on the in-process/test ctx. On the Temporal
    worker the run inputs are nested under ``ctx["inputs"]["_inputs"]``, so every real
    invocation was ledgered with ``identity_kind='user'`` and ``identity_sub=NULL`` —
    "which kind of identity" without "whose". Red when ``mcp_call`` stops resolving the
    actor through ``session_runner_gate.resolve_run_actor``.
    """
    with audit_store._conn() as conn:
        audit_store._exec(conn, "UPDATE mcp_servers SET token_strategy='user' "
                                "WHERE id='mcps_fx'")
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    out = await mcp_call_mod.mcp_call(
        # Exactly the Temporal shape: NO top-level ``initiator``.
        {"store": audit_store, "run_id": "run_tz", "vars": {"chain": TENANT},
         "vault": _Vault(), "principal_token": "alice-token",
         "inputs": {"_inputs": {"initiator": ALICE}}},
        server="fxrates", tool="rate_lookup", arguments={"pair": "USDVND"},
        step_id="lookup", run_id="run_tz", worker_id="an_do_gia")
    assert _ledger(audit_store, out["idempotency_key"]) == {
        "identity_kind": "user", "identity_sub": ALICE, "status": "succeeded"}
    with audit_store._conn() as conn:
        row = audit_store._fetchone(
            conn, "SELECT principal_sub FROM tool_invocations WHERE idempotency_key=%s",
            (out["idempotency_key"],))
    assert dict(row)["principal_sub"] == ALICE


@pytest.mark.asyncio
async def test_unlicensed_service_call_is_ledgered_as_failed(audit_store, gateway):
    """A refusal is still recorded (status failed + reason), so a missing licence is
    visible in the ledger instead of vanishing."""
    with audit_store._conn() as conn:
        audit_store._exec(conn, f"UPDATE {TABLE_SERVICE_GRANTS} SET revoked_at=NOW(), "
                                f"revoked_by=%s WHERE id='wsg_live'", (ADMIN,))
        conn.commit()
    with pytest.raises(mcp_call_mod.McpCallActivityError) as caught:
        await mcp_call_mod.mcp_call(
            {"store": audit_store, "run_id": "run_3", "initiator": ALICE,
             "vars": {"chain": TENANT}, "vault": _Vault()},
            server="fxrates", tool="rate_lookup", arguments={"pair": "USDVND"},
            step_id="lookup", run_id="run_3", worker_id="an_do_gia")
    assert caught.value.reason == "auth"
    key = mcp_call_mod.idempotency_key("run_3", "lookup")
    assert _ledger(audit_store, key)["status"] == "failed"
    assert _audit_payloads(audit_store, "tool.call.failed")[0]["reason"] == "auth"


# ── scheduled runs act for the person who armed the schedule ─────────────────

def _seed_workflow(store, *, workflow_id: str, created_by: str) -> None:
    with store._conn() as conn:
        store._exec(
            conn, "INSERT INTO workflows (id, tenant_id, name, definition_json, "
                  "status, created_by) VALUES (%s, %s, 'wf', '{}'::jsonb, "
                  "'published', %s)", (workflow_id, TENANT, created_by))
        conn.commit()


def _seed_schedule(store, *, workflow_id: str, created_by: str) -> None:
    with store._conn() as conn:
        store._exec(
            conn, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, "
                  "created_by) VALUES (%s, %s, %s, '0 8 * * *', %s)",
            (f"sch_{workflow_id}", TENANT, workflow_id, created_by))
        conn.commit()


def test_schedule_actor_is_the_schedule_creator(pg_store):
    _seed_workflow(pg_store, workflow_id="wf_1", created_by="builder.finance")
    _seed_schedule(pg_store, workflow_id="wf_1", created_by=ALICE)
    assert schedule_run_actor(pg_store, "wf_1") == ALICE


def test_schedule_actor_falls_back_to_the_workflow_creator(pg_store):
    """A legacy schedule row with no ``created_by`` still yields a person rather than
    nobody — otherwise every legacy cron run would stop at ``awaiting_login``."""
    _seed_workflow(pg_store, workflow_id="wf_2", created_by=ALICE)
    _seed_schedule(pg_store, workflow_id="wf_2", created_by="")
    assert schedule_run_actor(pg_store, "wf_2") == ALICE


def test_schedule_actor_is_none_when_unattributable(pg_store):
    _seed_workflow(pg_store, workflow_id="wf_3", created_by="")
    assert schedule_run_actor(pg_store, "wf_3") is None
    assert schedule_run_actor(pg_store, "wf_absent") is None


def test_stamp_schedule_actor_writes_the_run_input(pg_store):
    _seed_workflow(pg_store, workflow_id="wf_4", created_by=ALICE)
    _seed_schedule(pg_store, workflow_id="wf_4", created_by=ALICE)
    assert stamp_schedule_actor(pg_store, "wf_4", {"chain": TENANT}) == {
        "chain": TENANT, RUN_ACTOR_INPUT_KEY: ALICE}


def test_stamp_leaves_inputs_untouched_when_unattributable(pg_store):
    """No guessing and no sentinel: an unattributable schedule is left unstamped so the
    fetch step fails loud with ``awaiting_login`` instead of acting as someone."""
    _seed_workflow(pg_store, workflow_id="wf_5", created_by="")
    assert stamp_schedule_actor(pg_store, "wf_5", {"chain": TENANT}) == {
        "chain": TENANT}


def test_stamp_survives_a_store_failure(pg_store):
    """Best-effort by design (mirrors ``create_scheduled_run``'s service-session
    resolve): a lookup fault must not abort minting the run row."""
    class _Broken:
        def _conn(self):
            raise RuntimeError("db down")

    assert stamp_schedule_actor(_Broken(), "wf_6", {"a": 1}) == {"a": 1}


# ── the admin door ───────────────────────────────────────────────────────────

@pytest.fixture
def grant_api(pg_store, monkeypatch):
    """The route module with its store bound to the cloned DB (grants table applied)."""
    from services.api import routes_service_grants as mod

    with pg_store._conn() as conn:
        apply_to(conn)
        apply_postgres(conn)
    monkeypatch.setattr(mod, "_get_store", lambda: pg_store)
    return mod


class _Principal:
    def __init__(self, username=ADMIN, tenant_id=TENANT):
        self.username = username
        self.tenant_id = tenant_id
        self.roles = [ADMIN]
        self.is_admin = True
        self.kind = "human"


@pytest.mark.asyncio
async def test_api_grants_then_lists_then_revokes(grant_api):
    body = grant_api.GrantBody(
        server_key="fxrates", tool_name="rate_lookup",
        accountable_sub=ACCOUNTABLE, expires_in_days=7, reason="tỷ giá công khai")
    created = await grant_api.create_grant("an_do_gia", body, p=_Principal())
    assert created["ok"] is True

    listed = await grant_api.list_grants("an_do_gia", p=_Principal())
    assert listed["count"] == 1
    row = listed["grants"][0]
    assert row["is_live"] is True
    assert row["accountable_sub"] == ACCOUNTABLE and row["granted_by"] == ADMIN
    assert row["effects"] == "read"

    revoked = await grant_api.revoke_grant(created["grant_id"], p=_Principal())
    assert revoked["revoked"] is True
    assert (await grant_api.list_grants("an_do_gia", p=_Principal()))["count"] == 0
    # History survives the revoke (forensics), and the revoke is idempotent.
    history = await grant_api.list_grants(
        "an_do_gia", include_revoked=True, p=_Principal())
    assert history["count"] == 1 and history["grants"][0]["revoked_by"] == ADMIN
    again = await grant_api.revoke_grant(created["grant_id"], p=_Principal())
    assert again["revoked"] is False


@pytest.mark.asyncio
async def test_api_refuses_an_unaccountable_grant(grant_api):
    from services.api.errors import AppException

    body = grant_api.GrantBody(server_key="fxrates", accountable_sub="   ")
    with pytest.raises(AppException) as caught:
        await grant_api.create_grant("an_do_gia", body, p=_Principal())
    # TD-0539: canonical problem (error_registry), not HTTPException({dict}).
    assert caught.value.definition.status == 422
    assert caught.value.definition.code == "GRANT_NOT_ALLOWED"
    assert caught.value.resolution is not None


@pytest.mark.asyncio
async def test_api_refuses_a_tenantless_principal(grant_api):
    """A grant is tenant-scoped data taken from the VERIFIED identity, never the body —
    a tenant-less admin cannot create one."""
    from services.api.errors import AppException

    body = grant_api.GrantBody(server_key="fxrates", accountable_sub=ACCOUNTABLE)
    with pytest.raises(AppException) as caught:
        await grant_api.create_grant(
            "an_do_gia", body, p=_Principal(tenant_id=""))
    assert caught.value.definition.status == 403
    assert caught.value.definition.code == "TENANT_REQUIRED"


@pytest.mark.asyncio
async def test_api_expiry_ceiling_is_enforced_by_the_model(grant_api):
    """The request model caps ``expires_in_days`` at the module ceiling, so an
    over-long licence is rejected at the boundary (422 from validation)."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        grant_api.GrantBody(server_key="fxrates", accountable_sub=ACCOUNTABLE,
                            expires_in_days=9999)


@pytest.mark.asyncio
async def test_api_grant_is_usable_by_the_runtime_gate(grant_api, pg_store):
    """Boundary trace (rules.md §8.5): the row the ADMIN API writes is exactly the row
    the RUN-TIME gate reads — same tenant, worker, server, tool, one value end to end."""
    from services.runtime.tools.service_grants import assert_service_identity_allowed

    body = grant_api.GrantBody(server_key="fxrates", tool_name="rate_lookup",
                               accountable_sub=ACCOUNTABLE)
    created = await grant_api.create_grant("an_do_gia", body, p=_Principal())
    with pg_store._conn() as conn:
        grant = assert_service_identity_allowed(
            conn, tenant_id=TENANT, worker_id="an_do_gia", server_key="fxrates",
            tool_name="rate_lookup", effects="read")
    assert grant.id == created["grant_id"]
    assert grant.accountable_sub == ACCOUNTABLE


def test_api_default_lifetime_is_short_and_within_the_ceiling(grant_api):
    from services.runtime.tools.service_grants import MAX_GRANT_DAYS

    assert 0 < grant_api.DEFAULT_GRANT_DAYS <= MAX_GRANT_DAYS
    expires = datetime.now(timezone.utc) + timedelta(
        days=grant_api.DEFAULT_GRANT_DAYS)
    assert expires > datetime.now(timezone.utc)
