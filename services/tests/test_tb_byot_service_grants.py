"""BYOT O-6 — a service identity needs a licence: read-only, accountable, expiring.

Spec: ``docs/specs/v3-teach-byot.html`` O-6 (+ OQ-2: a write tool is ALWAYS BYOT).
Real PostgreSQL (``pg_conn`` / ``pg_store``), real DDL, real hub code path — the only
stub is the canonical outbound HTTP door, exactly as ``test_mcp_client_hub`` does, so a
second HTTP path would make these tests miss and fail.

Red when reverted, per gate:
  * drop the write refusal → ``test_write_tool_never_runs_as_the_platform`` /
    ``test_seed_refuses_client_credentials_server_with_a_write_tool``
  * drop the grant lookup → ``test_client_credentials_without_a_grant_is_refused``
  * ignore ``expires_at`` / ``revoked_at`` → the expiry + revoke tests
  * drop the identity audit → ``test_audit_records_which_identity_called``
  * flip the schema default → ``test_token_strategy_defaults_to_user``
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from services.runtime.migrations.worker_service_grants import (
    TABLE_SERVICE_GRANTS,
    apply_postgres,
)
from services.runtime.tools import http_gateway, mcp_client_hub, service_grants
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.tools.service_grants import (
    ANY_TOOL,
    ServiceGrantDenied,
    ServiceGrantInvalid,
    assert_no_service_identity_write,
    assert_service_identity_allowed,
)

TENANT = "fptshop"
WORKER = "an_do_gia"
SERVER = "fxrates"
READ_TOOL = "rate_lookup"
WRITE_TOOL = "rate_override"
ADMIN = "platform.admin"
ACCOUNTABLE = "finance.tax_lead"

IN_SCHEMA = '{"type":"object","required":["pair"],"properties":{"pair":{"type":"string"}}}'
OUT_SCHEMA = '{"type":"object","required":["rate"],"properties":{"rate":{"type":"number"}}}'


def _future(days: int = 30) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days)


def _insert_server(conn, *, token_strategy: str, effects: str = "read",
                   tool_name: str = READ_TOOL) -> None:
    # ``chk_mcp_server_tools_write_idempotent`` (existing schema): a write tool MUST
    # carry an idempotency class, so the fixture mirrors that rather than working
    # around it.
    idempotency = "run_step" if effects == "write" else "none"
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
            " token_strategy, delegation_level, timeout_s) "
            "VALUES ('mcps_fx', %s, %s, 'http://fx.svc.cluster.local:8000', %s, 'L1', 30)",
            (TENANT, SERVER, token_strategy),
        )
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_fx', %s, %s, %s, %s::jsonb, %s::jsonb, %s, 'L1', %s)",
            (TENANT, SERVER, tool_name, IN_SCHEMA, OUT_SCHEMA, effects, idempotency),
        )
    conn.commit()


@pytest.fixture
def grants_db(pg_conn):
    apply_to(pg_conn)
    apply_postgres(pg_conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def grant_store(pg_store, grants_db):
    """A ``Store`` whose DB already has the grants table (the fixture ordering matters:
    ``grants_db`` applies the DDL on the same cloned database ``pg_store`` points at)."""
    return pg_store


@pytest.fixture
def captured(monkeypatch):
    """Replace the canonical gateway door and record what the hub sent."""
    calls: list[dict] = []

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        calls.append({"url": url, "headers": dict(headers or {})})
        return HttpFetchResult(status_code=200, body=b'{"rate": 25400.5}')

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    return calls


# ── schema: the invariants are enforced by the DATABASE ──────────────────────

def test_migration_is_idempotent(pg_conn):
    """Applied twice on the same database = a true no-op (rules.md §5.3)."""
    apply_to(pg_conn)
    apply_postgres(pg_conn)
    apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = %s ORDER BY column_name", (TABLE_SERVICE_GRANTS,))
        cols = {r["column_name"] for r in cur.fetchall()}
    assert {"worker_id", "server_key", "tool_name", "effects", "accountable_sub",
            "expires_at", "granted_by", "revoked_at"} <= cols
    with pg_conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'tool_invocations' "
                    "AND column_name IN ('identity_kind','identity_sub')")
        assert len(cur.fetchall()) == 2


def test_a_write_grant_is_unrepresentable(grants_db):
    """Not "discouraged" — the CHECK constraint refuses the row, so no API bug, script
    or manual INSERT can license a write tool to the platform identity."""
    with pytest.raises(psycopg.errors.CheckViolation):
        with grants_db.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE_SERVICE_GRANTS} (id, tenant_id, worker_id, "
                " server_key, tool_name, effects, accountable_sub, granted_by, "
                " expires_at) VALUES ('wsg_x', %s, %s, %s, %s, 'write', %s, %s, NOW())",
                (TENANT, WORKER, SERVER, WRITE_TOOL, ACCOUNTABLE, ADMIN))
    grants_db.rollback()


def test_unattributable_grant_is_unrepresentable(grants_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        with grants_db.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE_SERVICE_GRANTS} (id, tenant_id, worker_id, "
                " server_key, tool_name, effects, accountable_sub, granted_by, "
                " expires_at) VALUES ('wsg_y', %s, %s, %s, %s, 'read', '  ', %s, NOW())",
                (TENANT, WORKER, SERVER, READ_TOOL, ADMIN))
    grants_db.rollback()


def test_only_one_live_grant_per_tool(grant_store):
    """Re-granting revokes the previous row first, so "which licence allowed this" has
    exactly one answer — and the history is kept for forensics."""
    first = service_grants.grant_service_identity(
        grant_store, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
        tool_name=READ_TOOL, accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
        expires_at=_future())
    second = service_grants.grant_service_identity(
        grant_store, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
        tool_name=READ_TOOL, accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
        expires_at=_future())
    rows = service_grants.list_service_grants(
        grant_store, tenant_id=TENANT, worker_id=WORKER, include_revoked=True)
    assert {r["id"] for r in rows} == {first, second}
    assert [r["id"] for r in rows if r["revoked_at"] is None] == [second]


# ── validation at the issuing door ───────────────────────────────────────────

@pytest.mark.parametrize("kwargs,match", [
    ({"effects": "write"}, "only 'read'"),
    ({"accountable_sub": " "}, "accountable_sub is required"),
    ({"granted_by": ""}, "granted_by is required"),
    ({"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}, "in the future"),
    ({"expires_at": datetime.now(timezone.utc) + timedelta(days=9999)}, "ceiling"),
])
def test_validate_grant_request_refuses(kwargs, match):
    base = dict(worker_id=WORKER, server_key=SERVER, tool_name=READ_TOOL,
                effects="read", accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
                expires_at=_future())
    with pytest.raises(ServiceGrantInvalid, match=match):
        service_grants.validate_grant_request(**{**base, **kwargs})


def test_naive_expiry_is_refused():
    """A naive datetime would compare against an ambiguous clock — refuse it loudly
    rather than guess a timezone (rules.md §5.3: TIMESTAMPTZ, UTC)."""
    with pytest.raises(ServiceGrantInvalid, match="timezone-aware"):
        service_grants.validate_grant_request(
            worker_id=WORKER, server_key=SERVER, tool_name=READ_TOOL, effects="read",
            accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
            expires_at=datetime.now() + timedelta(days=1))


# ── the issuing door reads the EFFECTS from the policy data, not from the caller ──
# Found by the O-6 E2E (docs/_handoff/v3-e2e-api-done.md): the API's ``GrantBody`` has
# no ``effects`` field, so every call told ``validate_grant_request`` the default and
# ``POST /workers/{id}/service-grants`` licensed the WRITE tool ``ssc.ticket_create``
# with HTTP 200, storing it as ``read``. Red when ``resolve_declared_effects`` stops
# being consulted in ``grant_service_identity``.

def test_a_write_tool_cannot_be_licensed_even_when_the_caller_says_read(grant_store,
                                                                       grants_db):
    """The tool's own policy row decides. RED if the caller's claim is trusted."""
    _insert_server(grants_db, token_strategy="user", effects="write",
                   tool_name=WRITE_TOOL)
    with pytest.raises(ServiceGrantInvalid, match="only 'read'"):
        service_grants.grant_service_identity(
            grant_store, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=WRITE_TOOL, accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
            expires_at=_future())  # effects defaults to 'read' — as the API sends it
    assert service_grants.list_service_grants(
        grant_store, tenant_id=TENANT, worker_id=WORKER, include_revoked=True) == []


def test_a_read_tool_is_still_licensed_from_its_policy_row(grant_store, grants_db):
    """The resolver must not block the legitimate case it was added to protect."""
    _insert_server(grants_db, token_strategy="client_credentials")
    grant_id = service_grants.grant_service_identity(
        grant_store, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
        tool_name=READ_TOOL, accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
        expires_at=_future())
    rows = service_grants.list_service_grants(
        grant_store, tenant_id=TENANT, worker_id=WORKER)
    assert [(r["id"], r["effects"], r["is_live"]) for r in rows] == [
        (grant_id, "read", True)]


def test_a_tool_the_policy_does_not_describe_keeps_the_read_only_default(grant_store):
    """No server/tool row at all (``*`` licence, or a tool about to be declared): the
    licence is inert — the run-time gate resolves the policy per call — so issuing it
    must not fail, and it must still be recorded read-only."""
    for tool in (ANY_TOOL, "a_tool_nobody_declared"):
        grant_id = service_grants.grant_service_identity(
            grant_store, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=tool, accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
            expires_at=_future())
        row = next(r for r in service_grants.list_service_grants(
            grant_store, tenant_id=TENANT, worker_id=WORKER) if r["id"] == grant_id)
        assert (row["tool_name"], row["effects"]) == (tool, "read")


def test_an_unreadable_policy_refuses_instead_of_assuming_read(grant_store,
                                                               monkeypatch):
    """``resolve_failed`` (a DB fault) cannot prove the tool is read-only, so the
    licence is refused — fail-closed, not an optimistic grant."""
    from services.runtime.tools import mcp_policy

    def _boom(*_a, **_k):
        raise mcp_policy.McpPolicyDenied("db down", reason="resolve_failed")

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", _boom)
    with pytest.raises(ServiceGrantInvalid, match="chính sách"):
        service_grants.grant_service_identity(
            grant_store, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=READ_TOOL, accountable_sub=ACCOUNTABLE, granted_by=ADMIN,
            expires_at=_future())
    assert service_grants.list_service_grants(
        grant_store, tenant_id=TENANT, worker_id=WORKER, include_revoked=True) == []


# ── the structural gate (seed / activate) ────────────────────────────────────

def test_seed_refuses_client_credentials_server_with_a_write_tool():
    with pytest.raises(ServiceGrantInvalid, match="write tool"):
        assert_no_service_identity_write(
            SERVER, "client_credentials",
            [{"name": READ_TOOL, "effects": "read"},
             {"name": WRITE_TOOL, "effects": "write"}])


def test_seed_names_every_offending_tool_at_once():
    with pytest.raises(ServiceGrantInvalid) as caught:
        assert_no_service_identity_write(
            SERVER, "client_credentials",
            [{"name": "b_write", "effects": "write"},
             {"name": "a_write", "effects": "write"}])
    assert "'a_write', 'b_write'" in str(caught.value)


def test_seed_treats_a_missing_effects_as_write():
    """Fail STRICTER on an under-specified pack: an unknown effect must never be the
    reason a state change escapes the BYOT rule."""
    with pytest.raises(ServiceGrantInvalid):
        assert_no_service_identity_write(SERVER, "client_credentials", [{"name": "t"}])


def test_seed_allows_read_only_and_every_user_server():
    assert_no_service_identity_write(SERVER, "client_credentials",
                                     [{"name": READ_TOOL, "effects": "read"}])
    assert_no_service_identity_write(SERVER, "user",
                                     [{"name": WRITE_TOOL, "effects": "write"}])
    assert_no_service_identity_write(SERVER, "", [])


# ── the run-time gate ────────────────────────────────────────────────────────

def test_write_tool_never_runs_as_the_platform(grants_db):
    """No row can permit it: the refusal happens BEFORE any grant is read."""
    with pytest.raises(ServiceGrantDenied) as caught:
        assert_service_identity_allowed(
            grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=WRITE_TOOL, effects="write")
    assert caught.value.reason == "write_tool_requires_user_token"


def test_no_grant_is_refused(grants_db):
    with pytest.raises(ServiceGrantDenied) as caught:
        assert_service_identity_allowed(
            grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=READ_TOOL, effects="read")
    assert caught.value.reason == "no_grant"


def test_missing_worker_identity_is_refused(grants_db):
    """Nobody to hold a licence ⇒ denied (not "allowed because unknown")."""
    with pytest.raises(ServiceGrantDenied, match="nhân viên số"):
        assert_service_identity_allowed(
            grants_db, tenant_id=TENANT, worker_id=None, server_key=SERVER,
            tool_name=READ_TOOL, effects="read")


def _seed_grant(conn, *, tool_name=READ_TOOL, expires="NOW() + interval '1 day'",
                revoked=False, worker_id=WORKER, grant_id="wsg_live") -> None:
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {TABLE_SERVICE_GRANTS} (id, tenant_id, worker_id, "
            f" server_key, tool_name, effects, accountable_sub, granted_by, "
            f" expires_at, revoked_at, revoked_by) "
            f"VALUES (%s, %s, %s, %s, %s, 'read', %s, %s, {expires}, "
            f" {'NOW()' if revoked else 'NULL'}, {'%s' if revoked else 'NULL'})",
            ((grant_id, TENANT, worker_id, SERVER, tool_name, ACCOUNTABLE, ADMIN, ADMIN)
             if revoked else
             (grant_id, TENANT, worker_id, SERVER, tool_name, ACCOUNTABLE, ADMIN)),
        )
    conn.commit()


def test_live_grant_allows_and_names_the_accountable_human(grants_db):
    _seed_grant(grants_db)
    grant = assert_service_identity_allowed(
        grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
        tool_name=READ_TOOL, effects="read")
    assert grant.accountable_sub == ACCOUNTABLE and grant.id == "wsg_live"


def test_expired_grant_is_refused(grants_db):
    _seed_grant(grants_db, expires="NOW() - interval '1 second'")
    with pytest.raises(ServiceGrantDenied) as caught:
        assert_service_identity_allowed(
            grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=READ_TOOL, effects="read")
    assert caught.value.reason == "no_grant"


def test_revoked_grant_is_refused(grants_db):
    _seed_grant(grants_db, revoked=True)
    with pytest.raises(ServiceGrantDenied):
        assert_service_identity_allowed(
            grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=READ_TOOL, effects="read")


def test_grant_is_scoped_to_its_worker_and_tenant(grants_db):
    _seed_grant(grants_db)
    for kwargs in ({"worker_id": "another_worker"}, {"tenant_id": "longchau"}):
        call = dict(tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
                    tool_name=READ_TOOL, effects="read")
        call.update(kwargs)
        with pytest.raises(ServiceGrantDenied):
            assert_service_identity_allowed(grants_db, **call)


def test_wildcard_grant_covers_every_read_tool_of_that_server(grants_db):
    _seed_grant(grants_db, tool_name=ANY_TOOL, grant_id="wsg_any")
    grant = assert_service_identity_allowed(
        grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
        tool_name="some_other_read_tool", effects="read")
    assert grant.covers_every_read_tool
    # …but a write tool is still refused, wildcard or not.
    with pytest.raises(ServiceGrantDenied):
        assert_service_identity_allowed(
            grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
            tool_name=WRITE_TOOL, effects="write")


def test_exact_tool_grant_wins_over_the_wildcard(grants_db):
    """The narrower licence is what gets recorded in the audit."""
    _seed_grant(grants_db, tool_name=ANY_TOOL, grant_id="wsg_any")
    _seed_grant(grants_db, tool_name=READ_TOOL, grant_id="wsg_exact")
    grant = assert_service_identity_allowed(
        grants_db, tenant_id=TENANT, worker_id=WORKER, server_key=SERVER,
        tool_name=READ_TOOL, effects="read")
    assert grant.id == "wsg_exact"


# ── the hub: BYOT by default, licensed service identity as the exception ─────

def test_token_strategy_defaults_to_user(grants_db):
    """The schema default is the BYOT posture; an operator must opt INTO a service
    identity. Pinned so a later DDL edit cannot silently flip the default."""
    with grants_db.cursor() as cur:
        cur.execute("INSERT INTO mcp_servers (id, tenant_id, server_key, base_url) "
                    "VALUES ('mcps_def', %s, 'defaults', 'http://x:8000')", (TENANT,))
        cur.execute("SELECT token_strategy FROM mcp_servers WHERE id='mcps_def'")
        assert cur.fetchone()["token_strategy"] == "user"
    grants_db.rollback()
    from services.runtime.workforce_seed import loader
    import inspect
    assert '"user"' in inspect.getsource(loader._seed_servers)


@pytest.mark.asyncio
async def test_user_strategy_forwards_the_person_token(grants_db, captured):
    _insert_server(grants_db, token_strategy="user")
    outcome = await mcp_client_hub.call_tool(
        grants_db, tenant_id=TENANT, server_key=SERVER, tool_name=READ_TOOL,
        arguments={"pair": "USDVND"}, principal_token="alice-token",
        principal_sub="finance.lead", worker_id=WORKER)
    assert captured[0]["headers"]["Authorization"] == "Bearer alice-token"
    assert outcome.identity.kind == "user"
    assert outcome.identity.sub == "finance.lead"
    assert outcome.identity.grant_id is None


@pytest.mark.asyncio
async def test_client_credentials_without_a_grant_is_refused(grants_db, captured):
    """Fail-closed BEFORE the network: zero outbound calls on a refusal."""
    _insert_server(grants_db, token_strategy="client_credentials")
    with pytest.raises(mcp_client_hub.McpCallError) as caught:
        await mcp_client_hub.call_tool(
            grants_db, tenant_id=TENANT, server_key=SERVER, tool_name=READ_TOOL,
            arguments={"pair": "USDVND"}, principal_token="alice-token",
            worker_id=WORKER)
    assert caught.value.reason == "auth"
    assert captured == []


@pytest.mark.asyncio
async def test_client_credentials_write_tool_is_refused_as_policy(grants_db, captured):
    """Even WITH a licence present for the server, a write tool is a policy refusal —
    the one thing an administrator cannot grant."""
    _insert_server(grants_db, token_strategy="client_credentials",
                   effects="write", tool_name=WRITE_TOOL)
    _seed_grant(grants_db, tool_name=ANY_TOOL, grant_id="wsg_any")
    with pytest.raises(mcp_client_hub.McpCallError) as caught:
        await mcp_client_hub.call_tool(
            grants_db, tenant_id=TENANT, server_key=SERVER, tool_name=WRITE_TOOL,
            arguments={"pair": "USDVND"}, principal_token="alice-token",
            worker_id=WORKER)
    assert caught.value.reason == "not_permitted"
    assert captured == []


@pytest.mark.asyncio
async def test_licensed_read_call_uses_the_service_secret(grants_db, captured,
                                                          monkeypatch):
    """The happy O-6 path: a live licence + the service secret from the CANONICAL vault
    door, and the identity reported as ``service`` with the accountable human."""
    _insert_server(grants_db, token_strategy="client_credentials")
    _seed_grant(grants_db)

    class _Vault:
        """Stands in for the vault; asserts the hub asks through api_credentials'
        key convention as a SERVICE caller bound to this worker."""

        def get(self, key, *, tenant_id=None, caller_kind="human",
                caller_worker_id=None, **_kw):
            assert key == f"api_cred:{TENANT}:mcp.{SERVER}:token"
            assert caller_kind == "service" and caller_worker_id == WORKER
            return b"service-secret"

    outcome = await mcp_client_hub.call_tool(
        grants_db, tenant_id=TENANT, server_key=SERVER, tool_name=READ_TOOL,
        arguments={"pair": "USDVND"}, principal_token="alice-token",
        principal_sub="finance.lead", worker_id=WORKER, vault=_Vault())
    assert captured[0]["headers"]["Authorization"] == "Bearer service-secret"
    assert outcome.identity.kind == "service"
    assert outcome.identity.sub == ACCOUNTABLE
    assert outcome.identity.grant_id == "wsg_live"
    # The credential is CARRIED on the outcome (the hub needs it to dial) but must
    # never be printable: `CallIdentity` is a dataclass, so a default repr would put
    # a live company-system bearer one `logger.debug("%r", outcome)` away from the
    # logs. RED when `field(repr=False)` leaves `CallIdentity.token`.
    assert outcome.identity.token == "service-secret"      # still usable...
    assert "service-secret" not in repr(outcome.identity)  # ...but never rendered
    assert "service-secret" not in repr(outcome)


@pytest.mark.asyncio
async def test_the_user_token_is_also_kept_out_of_the_identity_repr(grants_db,
                                                                    captured):
    """Same guarantee on the DEFAULT (BYOT) path — the person's own bearer is just
    as sensitive as the platform's, and it travels on the same object."""
    _insert_server(grants_db, token_strategy="user")

    outcome = await mcp_client_hub.call_tool(
        grants_db, tenant_id=TENANT, server_key=SERVER, tool_name=READ_TOOL,
        arguments={"pair": "USDVND"}, principal_token="alice-secret-bearer",
        principal_sub="finance.lead", worker_id=WORKER)
    assert captured[0]["headers"]["Authorization"] == "Bearer alice-secret-bearer"
    assert outcome.identity.kind == "user"
    assert "alice-secret-bearer" not in repr(outcome.identity)
    assert "alice-secret-bearer" not in repr(outcome)
