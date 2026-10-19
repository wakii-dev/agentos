"""MCP tool policy — resolution, the two-layer intersection, and the fail-closed edges.

Every refusal below is RED when the corresponding guard is removed from
``mcp_policy``, which is the point: this is a governance surface, so "it allowed
the call" must be a deliberate, tested outcome rather than a default.
"""
from __future__ import annotations

import pytest

from services.runtime.tools import mcp_policy
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"


@pytest.fixture
def mcp_db(pg_conn):
    """A migrated DB with the MCP hub tables applied + one server and two tools.

    The DDL is applied from :mod:`services.runtime.tools.mcp_schema_ddl` — the same
    text the migration INTEGRATION REQUEST will run — so the tests and the
    migration can never diverge (mirrors ``intent/schema_ddl.apply_to``).
    """
    apply_to(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
            " token_strategy, delegation_level, timeout_s) "
            "VALUES ('mcps_1', %s, 'inside', 'http://inside.svc:8000', 'user', "
            " 'L1', 30)",
            (TENANT,),
        )
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_1', %s, 'inside', 'leave_balance', "
            " '{\"type\":\"object\"}', '{\"type\":\"object\"}', 'read', 'L1', 'none')",
            (TENANT,),
        )
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_2', %s, 'inside', 'write_thing', "
            " '{\"type\":\"object\"}', '{\"type\":\"object\"}', 'write', 'L1', "
            " 'run_step')",
            (TENANT,),
        )
    pg_conn.commit()
    return pg_conn


def _resolve(conn, tool="leave_balance", server="inside", tenant=TENANT):
    return mcp_policy.resolve_tool_policy(
        conn, tenant_id=tenant, server_key=server, tool_name=tool)


# ── happy path ───────────────────────────────────────────────────────────────


def test_resolves_server_and_tool_metadata(mcp_db):
    policy = _resolve(mcp_db)
    assert policy.base_url == "http://inside.svc:8000"
    assert policy.token_strategy == "user"
    assert policy.timeout_s == 30
    assert policy.effects == "read"
    assert policy.idempotency == "none"
    assert policy.policy_revision  # a revision marker is always recorded


# ── the effects-aware delegation floor ───────────────────────────────────────


def test_read_tool_keeps_its_declared_level_and_needs_no_approval(mcp_db):
    """A READ must not be floored to L3.

    Regression guard: flooring every call made ``inside.leave_balance`` (L1, read)
    demand a human approval ancestor, which would have put a signature in front of
    simply looking up a leave balance — and contradicted the registry data.
    """
    policy = _resolve(mcp_db, tool="leave_balance")
    assert policy.delegation_level == "L1"
    assert policy.needs_approval is False
    assert policy.is_write is False


def test_write_tool_is_floored_to_the_action_floor_level(mcp_db):
    """A WRITE declared L1 still acts at L3, so it needs an approval ancestor."""
    policy = _resolve(mcp_db, tool="write_thing")
    assert policy.tool_delegation_level == "L1"   # as declared
    assert policy.delegation_level == "L3"        # as it ACTS
    assert policy.needs_approval is True
    assert policy.is_write is True


def test_unparseable_level_tightens_rather_than_opens():
    """A corrupt level must raise the gate, never lower it."""
    assert mcp_policy.effective_level("nonsense", effects="read") == "L5"
    assert mcp_policy.requires_approval("L5") is True


# ── fail-closed refusals (each RED if its guard is removed) ──────────────────


def test_unknown_server_is_refused(mcp_db):
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db, server="nope")
    assert err.value.reason == "unknown_server"


def test_unknown_tool_is_refused(mcp_db):
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db, tool="nope")
    assert err.value.reason == "unknown_tool"


def test_disabled_server_is_refused(mcp_db):
    with mcp_db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET enabled = FALSE")
    mcp_db.commit()
    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db)
    assert err.value.reason == "server_disabled"


def test_disabled_tool_is_refused(mcp_db):
    with mcp_db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET enabled = FALSE "
                    "WHERE tool_name = 'leave_balance'")
    mcp_db.commit()
    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db)
    assert err.value.reason == "tool_disabled"


def test_other_tenant_cannot_resolve_this_tenants_server(mcp_db):
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db, tenant="long_chau")
    assert err.value.reason == "unknown_server"


# ── the tenant layer: intersection, never widening ───────────────────────────


def test_allow_tools_null_inherits_the_platform_layer(mcp_db):
    """NULL = "operator did not narrow", so the tool catalogue stands."""
    assert _resolve(mcp_db).tool_name == "leave_balance"


def test_allow_tools_narrows_to_its_list(mcp_db):
    with mcp_db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET allow_tools = '[\"write_thing\"]'::jsonb")
    mcp_db.commit()
    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db, tool="leave_balance")
    assert err.value.reason == "not_in_allow_list"
    assert _resolve(mcp_db, tool="write_thing").tool_name == "write_thing"


def test_empty_allow_tools_denies_everything(mcp_db):
    """``[]`` is an explicit deny-all, not "unset"."""
    with mcp_db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET allow_tools = '[]'::jsonb")
    mcp_db.commit()
    mcp_policy.invalidate_policy_cache()
    for tool in ("leave_balance", "write_thing"):
        with pytest.raises(mcp_policy.McpPolicyDenied):
            _resolve(mcp_db, tool=tool)


def test_allow_tools_cannot_widen_beyond_the_tool_catalogue(mcp_db):
    """Listing a tool the platform layer never declared does NOT create it."""
    with mcp_db.cursor() as cur:
        cur.execute(
            "UPDATE mcp_servers SET allow_tools = '[\"ghost_tool\"]'::jsonb")
    mcp_db.commit()
    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db, tool="ghost_tool")
    assert err.value.reason == "unknown_tool"


def test_malformed_allow_tools_is_refused_not_ignored(mcp_db):
    """A policy we cannot parse must deny; ignoring it would silently un-narrow."""
    with mcp_db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET allow_tools = '\"oops\"'::jsonb")
    mcp_db.commit()
    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        _resolve(mcp_db)
    assert err.value.reason == "malformed_policy"


def test_resolution_failure_denies_instead_of_defaulting():
    """Unlike guard_policy there is no safe fallback policy, so a broken
    connection must DENY rather than degrade to some permissive default."""

    class Boom:
        def cursor(self):
            raise RuntimeError("connection gone")

    with pytest.raises(mcp_policy.McpPolicyDenied) as err:
        mcp_policy.resolve_tool_policy(
            Boom(), tenant_id=TENANT, server_key="inside", tool_name="leave_balance")
    assert err.value.reason == "resolve_failed"


# ── the activate/seed-time structural gate ───────────────────────────────────


def _definition(with_approval: bool) -> dict:
    steps: list[dict] = [{"id": "read", "type": "activity", "depends_on": []}]
    if with_approval:
        steps.append({"id": "appr", "type": "approval", "depends_on": ["read"]})
        steps.append({"id": "write", "type": "activity", "depends_on": ["appr"]})
    else:
        steps.append({"id": "write", "type": "activity", "depends_on": ["read"]})
    return {"steps": steps}


def test_approval_ancestor_required_for_l3_step():
    with pytest.raises(ValueError, match="approval"):
        mcp_policy.assert_approval_ancestor(
            _definition(with_approval=False), levels={"write": "L3"})


def test_approval_ancestor_satisfied_transitively():
    """The approval need not be the immediate parent, only an ancestor."""
    mcp_policy.assert_approval_ancestor(
        _definition(with_approval=True), levels={"write": "L3"})


def test_low_level_step_needs_no_approval_ancestor():
    mcp_policy.assert_approval_ancestor(
        _definition(with_approval=False), levels={"write": "L1"})
