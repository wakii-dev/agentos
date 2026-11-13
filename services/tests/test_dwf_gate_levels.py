"""Catalog delegation level honours the server's declaration (factory R-10, enabler §Đăng ký).

ONE level function (``mcp_catalog_levels.derived_level``) serves the catalog, the
run-time policy (``mcp_policy.effective_level``) and the activation gate (``mcp_gate``).
Rule: a declared level (``Tool._meta["io.agentos/delegation-level"]`` or the seeded
catalog row) is honoured; a DESTRUCTIVE write never goes below L3; a write with no
declaration stays at the L3 floor (fail-safe). Red when reverted: ``derived_level`` back
to "read ⇒ L0 else L3" → the L2 / read-L3 / seeded-L2 cases fail.
"""
from __future__ import annotations

import pytest

from services.runtime.tools import mcp_catalog_sync as sync
from services.runtime.tools import mcp_policy

from .test_mcp_catalog_sync import READ, WRITE, _refresh, _row, _tool, db  # noqa: F401

NOTIFY = {"readOnlyHint": False, "destructiveHint": False}   # e.g. a templated comment


def _declared(level: str) -> dict:
    return {"_meta": {sync.DELEGATION_META_KEY: level}}


@pytest.mark.parametrize("effects,declared,destructive,expected", [
    ("read", None, False, "L0"),
    ("read", "L3", False, "L3"),            # PII export: a read the server gates at L3
    ("write", None, True, "L3"),            # fail-safe floor
    ("write", None, False, "L3"),           # no declaration ⇒ floor, even non-destructive
    ("write", "L2", False, "L2"),           # templated notification (spec: L2)
    ("write", "L2", True, "L3"),            # destructive never below L3
    ("write", "L4", True, "L4"),            # a stricter declaration is kept
    ("write", "LX", False, "L5"),           # a corrupt STORED level tightens to L5
    ("read", "l2 ", False, "L2"),           # normalised
])
def test_derived_level(effects, declared, destructive, expected):
    assert sync.derived_level(effects, declared=declared, destructive=destructive) == expected


def test_destructive_is_the_mcp_default():
    assert sync.is_destructive(None) and sync.is_destructive({"readOnlyHint": False})
    assert not sync.is_destructive(NOTIFY)


def test_refresh_honours_a_declared_level(db):
    _refresh(db, [_tool("ssc_comment", NOTIFY, **_declared("L2")),
                  _tool("ssc_close", WRITE, **_declared("L2")),
                  _tool("ssc_export", READ, **_declared("L3")),
                  _tool("ssc_create", WRITE)])
    levels = {t: _row(db, "ssc", t)["delegation_level"]
              for t in ("comment", "close", "export", "create")}
    assert levels == {"comment": "L2", "close": "L3", "export": "L3", "create": "L3"}


def test_a_refresh_keeps_the_seeded_catalog_level(db):
    _refresh(db, [_tool("ssc_comment", NOTIFY)])
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET source='seed', delegation_level='L2' "
                    "WHERE tenant_id='fptshop' AND tool_name='comment'")
    db.commit()
    _refresh(db, [_tool("ssc_comment", NOTIFY)])
    assert _row(db, "ssc", "comment")["delegation_level"] == "L2"
    _refresh(db, [_tool("ssc_comment", WRITE)])           # upstream turns destructive
    assert _row(db, "ssc", "comment")["delegation_level"] == "L3"


def test_a_write_kept_despite_an_upstream_read_ignores_the_read_declaration(db):
    _refresh(db, [_tool("ssc_create", WRITE)])
    _refresh(db, [_tool("ssc_create", READ, **_declared("L0"))])
    row = _row(db, "ssc", "create")
    assert (row["effects"], row["delegation_level"]) == ("write", "L3")


def test_a_malformed_wire_declaration_is_ignored_not_trusted():
    assert sync.declared_level({"_meta": {sync.DELEGATION_META_KEY: "LX"}}) is None


# ── enforcement: the policy + gate use THE same level (orchestrator 2026-10-24) ──

def _write_step(step_id: str, tool: str) -> dict:
    return {"id": step_id, "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": step_id, "server": "ssc", "tool": tool,
                       "idempotency": "run_step", "compiled_effects": "write",
                       "arguments": {}},
            "mcp_for": {"op_kind": "tool_call", "op_id": "o1"}}


def _gate(db, tool: str) -> None:
    from services.runtime.tools.mcp_gate import assert_mcp_gate, db_tool_lookup

    with db.cursor() as cur:
        assert_mcp_gate({"steps": [_write_step("notify", tool)]},
                        tool_lookup=db_tool_lookup(cur, "fptshop"))


def _policy(db, tool: str):
    mcp_policy.invalidate_policy_cache()
    return mcp_policy.resolve_tool_policy(db, tenant_id="fptshop", server_key="ssc",
                                          tool_name=tool)


def test_a_declared_l2_notify_runs_without_approval(db):
    _refresh(db, [_tool("ssc_comment", NOTIFY, **_declared("L2"))])
    policy = _policy(db, "comment")
    assert (policy.delegation_level, policy.needs_approval) == ("L2", False)
    _gate(db, "comment")                                     # no approval step: allowed


def test_a_declared_l2_tool_marked_destructive_still_needs_approval(db):
    from services.runtime.tools.mcp_gate import McpGateError

    _refresh(db, [_tool("ssc_close", WRITE, **_declared("L2"))])
    policy = _policy(db, "close")
    assert (policy.delegation_level, policy.needs_approval) == ("L3", True)
    with pytest.raises(McpGateError, match="ERR_MCP_APPROVAL_REQUIRED"):
        _gate(db, "close")


def test_an_undeclared_write_needs_approval_even_if_non_destructive(db):
    from services.runtime.tools.mcp_gate import McpGateError

    _refresh(db, [_tool("ssc_create", NOTIFY)])
    assert _policy(db, "create").needs_approval
    with pytest.raises(McpGateError, match="ERR_MCP_APPROVAL_REQUIRED"):
        _gate(db, "create")


def test_policy_reads_destructive_from_the_row_not_a_second_rule(db):
    """A stored L2 write WITHOUT annotations (e.g. seeded) is destructive by default."""
    _refresh(db, [_tool("ssc_comment", NOTIFY, **_declared("L2"))])
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET annotations = NULL "
                    "WHERE tenant_id='fptshop' AND tool_name='comment'")
    db.commit()
    assert _policy(db, "comment").delegation_level == "L3"


def test_an_admin_level_can_only_raise(db):
    _refresh(db, [_tool("ssc_comment", NOTIFY, **_declared("L2"))])
    with pytest.raises(sync.CatalogError) as err:
        sync.set_tool_override(db, tenant_id="fptshop", server_key="ssc", tool_name="comment",
                               effects=None, delegation_level="L1", reason="lower it pls",
                               actor="admin")
    assert err.value.code == "write_below_floor"
    view = sync.set_tool_override(db, tenant_id="fptshop", server_key="ssc",
                                  tool_name="comment", effects=None, delegation_level="L4",
                                  reason="tighten for now", actor="admin")
    assert view["delegation_level"] == "L4" and _policy(db, "comment").needs_approval
