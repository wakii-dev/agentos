"""Manager directory — source order, provenance, and the refusal to guess.

The most important test here is the LAST one: when no source knows, the lookup
raises. An approval sent to the wrong person is not an approval, so "pick a
plausible manager" must never be reachable.
"""
from __future__ import annotations

import pytest

from services.runtime.directory import ManagerNotFound, resolve_manager
from services.runtime.tools import http_gateway, mcp_policy
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
USER = "finance.lead"
BOSS = "finance.approver"

HRM_IN = (
    '{"type":"object","required":["employee_id"],'
    '"properties":{"employee_id":{"type":"string"}}}'
)
HRM_OUT = (
    '{"type":"object","required":["manager_username"],'
    '"properties":{"manager_username":{"type":"string"},'
    '"manager_email":{"type":"string"},'
    '"manager_display_name":{"type":"string"}}}'
)


@pytest.fixture
def db(pg_conn):
    apply_to(pg_conn)
    mcp_policy.invalidate_policy_cache()
    return pg_conn


def _add_override(conn, *, user=USER, manager=BOSS, tenant=TENANT, row_id="umo_1"):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO user_manager_override (id, tenant_id, user_username, "
            " manager_username, manager_email, manager_display_name) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (row_id, tenant, user, manager, f"{manager}@example.com", "Trưởng phòng"),
        )
    conn.commit()


def _add_hrm_tool(conn):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
            " token_strategy, delegation_level, timeout_s) "
            "VALUES ('mcps_hrm', %s, 'hrm', 'http://hrm.svc.cluster.local:8000', "
            " 'user', 'L1', 30)", (TENANT,))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_hrm', %s, 'hrm', 'manager_of', %s::jsonb, %s::jsonb, "
            " 'read', 'L1', 'none')", (TENANT, HRM_IN, HRM_OUT))
    conn.commit()
    mcp_policy.invalidate_policy_cache()


# ── source 1: the token claim ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_claim_string_wins_and_records_provenance(db):
    ref = await resolve_manager(
        db, tenant_id=TENANT, username=USER, claims={"manager": BOSS})
    assert ref.username == BOSS
    assert ref.source == "keycloak"
    assert ref.resolved_at  # provenance always carries WHEN


@pytest.mark.asyncio
async def test_claim_object_form_is_accepted(db):
    ref = await resolve_manager(
        db, tenant_id=TENANT, username=USER,
        claims={"manager": {"username": BOSS, "email": "b@example.com",
                            "name": "Trưởng phòng"}})
    assert (ref.username, ref.email, ref.display_name) == (
        BOSS, "b@example.com", "Trưởng phòng")
    assert ref.source == "keycloak"


@pytest.mark.asyncio
async def test_blank_claim_falls_through_instead_of_returning_an_empty_approver(db):
    """An empty username would reach an approvals row that nobody can act on."""
    _add_override(db)
    ref = await resolve_manager(
        db, tenant_id=TENANT, username=USER, claims={"manager": "   "})
    assert ref.source == "user_override"


# ── source 2: the HRM registry tool ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_hrm_tool_answers_when_no_claim(db, monkeypatch):
    _add_hrm_tool(db)

    async def _fake(client, method, url, **kwargs):
        assert url.endswith("/tools/manager_of")
        return HttpFetchResult(
            status_code=200,
            body=b'{"manager_username": "finance.approver", '
                 b'"manager_display_name": "Truong phong"}')

    monkeypatch.setattr(http_gateway, "fetch", _fake)
    ref = await resolve_manager(
        db, tenant_id=TENANT, username=USER, principal_token="usertok")
    assert ref.username == BOSS
    assert ref.source == "hrm"


@pytest.mark.asyncio
async def test_hrm_unavailable_falls_through_to_the_override(db, monkeypatch):
    """A broken HRM integration must not become a wrong approver — it degrades to
    the next source, and (see below) to a loud failure if none answers."""
    _add_hrm_tool(db)
    _add_override(db)

    async def _down(client, method, url, **kwargs):
        return HttpFetchResult(status_code=503, body=b"{}")

    monkeypatch.setattr(http_gateway, "fetch", _down)
    ref = await resolve_manager(
        db, tenant_id=TENANT, username=USER, principal_token="usertok")
    assert ref.source == "user_override"


@pytest.mark.asyncio
async def test_hrm_not_registered_is_not_an_error(db):
    """No ``hrm`` server row at all ⇒ the source simply cannot answer."""
    _add_override(db)
    ref = await resolve_manager(db, tenant_id=TENANT, username=USER)
    assert ref.source == "user_override"


# ── source 3 + the refusal to guess ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_override_row_is_used_with_its_contact_details(db):
    _add_override(db)
    ref = await resolve_manager(db, tenant_id=TENANT, username=USER)
    assert (ref.username, ref.source) == (BOSS, "user_override")
    assert ref.email == f"{BOSS}@example.com"


@pytest.mark.asyncio
async def test_disabled_override_is_ignored(db):
    _add_override(db)
    with db.cursor() as cur:
        cur.execute("UPDATE user_manager_override SET enabled = FALSE")
    db.commit()
    with pytest.raises(ManagerNotFound):
        await resolve_manager(db, tenant_id=TENANT, username=USER)


@pytest.mark.asyncio
async def test_no_source_knows_raises_rather_than_guessing(db):
    """THE core guarantee: the flow stops in a state a human can fix."""
    with pytest.raises(ManagerNotFound, match="không được đoán"):
        await resolve_manager(db, tenant_id=TENANT, username=USER)


@pytest.mark.asyncio
async def test_another_tenants_override_is_not_visible(db):
    _add_override(db, tenant="long_chau")
    with pytest.raises(ManagerNotFound):
        await resolve_manager(db, tenant_id=TENANT, username=USER)


@pytest.mark.asyncio
async def test_self_approval_is_refused_even_from_a_claim(db):
    """Self-approval is not an approval, whatever the directory says."""
    with pytest.raises(ManagerNotFound, match="chính người xin"):
        await resolve_manager(
            db, tenant_id=TENANT, username=USER, claims={"manager": USER})


@pytest.mark.asyncio
async def test_missing_tenant_or_username_is_refused(db):
    with pytest.raises(ManagerNotFound):
        await resolve_manager(db, tenant_id="", username=USER)
    with pytest.raises(ManagerNotFound):
        await resolve_manager(db, tenant_id=TENANT, username="")


def test_schema_forbids_a_self_referencing_override_row(pg_conn):
    """Defence in depth: the CHECK means no writer can grant self-approval."""
    import psycopg

    apply_to(pg_conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO user_manager_override (id, tenant_id, "
                " user_username, manager_username) VALUES ('x', %s, %s, %s)",
                (TENANT, USER, USER))
    pg_conn.rollback()


def test_manager_ref_payload_shape(db):
    """The ``approvals.payload_json.manager`` contract (§2.7)."""
    from services.runtime.directory import ManagerRef

    ref = ManagerRef(username=BOSS, email=None, display_name=None,
                     source="user_override", resolved_at="2026-10-16T00:00:00Z")
    assert set(ref.to_payload()) == {
        "username", "email", "display_name", "source", "resolved_at"}
