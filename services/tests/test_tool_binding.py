"""Tests for the tool-binding gate (authoring-loop R-A3).

The gate is fail-closed: deny-by-default permit, explicit-vs-inherited
allow-list resolution, delegation-level enforcement, and the documented
(fetch, http_fetch) override.
"""
from __future__ import annotations

import pytest

from services.runtime.tools.binding import (DELEGATION_OVERRIDES,
                                             ToolNotPermitted,
                                             check_tool_delegation,
                                             known_tool_names, permit_tool,
                                             resolve_allowed_tools, tool_catalog)


class TestCatalog:
    def test_builtins_seeded(self):
        names = known_tool_names()
        assert {"http_fetch", "db_query", "redact_text"} <= names

    def test_tool_catalog_returns_descriptors(self):
        cat = tool_catalog()
        assert all("name" in t and "delegation_level" in t for t in cat)


class TestResolveAllowedTools:
    def test_explicit_wins(self):
        assert resolve_allowed_tools({"skill_type": "fetch", "allowed_tools": ["db_query"]}) == ["db_query"]

    def test_explicit_empty_is_deny_all(self):
        assert resolve_allowed_tools({"skill_type": "fetch", "allowed_tools": []}) == []

    def test_inherits_skill_type_defaults(self):
        assert resolve_allowed_tools({"skill_type": "fetch"}) == ["http_fetch"]

    def test_skill_type_without_defaults(self):
        assert resolve_allowed_tools({"skill_type": "transform"}) == []

    def test_unknown_skill_type_is_deny_all(self):
        assert resolve_allowed_tools({"skill_type": "orchestrate"}) == []


class TestPermitTool:
    def test_permits_listed_tool(self):
        permit_tool(["http_fetch"], "http_fetch")  # no raise

    def test_denies_unlisted_tool(self):
        with pytest.raises(ToolNotPermitted):
            permit_tool(["http_fetch"], "db_query")

    def test_empty_allowlist_denies_everything(self):
        with pytest.raises(ToolNotPermitted):
            permit_tool([], "http_fetch")


class TestDelegationGate:
    def test_within_budget_ok(self):
        # transform L3 vs redact_text L0
        assert check_tool_delegation("transform", "redact_text") is None

    def test_over_budget_rejected(self):
        # form_upload L0 vs http_fetch L1
        msg = check_tool_delegation("form_upload", "http_fetch")
        assert msg and "delegation" in msg

    def test_fetch_http_override(self):
        assert ("fetch", "http_fetch") in DELEGATION_OVERRIDES
        assert check_tool_delegation("fetch", "http_fetch") is None

    def test_unknown_skill_type_not_gated(self):
        assert check_tool_delegation("orchestrate", "http_fetch") is None

    def test_unknown_tool_not_gated_here(self):
        assert check_tool_delegation("transform", "nonexistent") is None


class TestMcpToolDelegation:
    """``check_mcp_tool_delegation`` (spec mcp-enablement R-1, OQ-6, ADR-0073)."""

    def test_a_read_binds_to_fetch_at_l0_whatever_its_declared_level(self):
        # RED if the OQ-6 read level is replaced by the tool's declared level: an L1
        # read (the shipped inside.leave_balance) would no longer bind to L0 fetch.
        from services.runtime.tools.binding import check_mcp_tool_delegation

        assert check_mcp_tool_delegation("fetch", effects="read", tool_level="L1") is None

    def test_a_read_does_not_bind_to_a_non_fetch_skill(self):
        from services.runtime.tools.binding import check_mcp_tool_delegation

        assert "fetch skill" in check_mcp_tool_delegation(
            "transform", effects="read", tool_level="L0")

    def test_a_write_binds_only_to_action(self):
        from services.runtime.tools.binding import check_mcp_tool_delegation

        assert check_mcp_tool_delegation("action", effects="write", tool_level="L1") is None
        assert "action skill" in check_mcp_tool_delegation(
            "fetch", effects="write", tool_level="L3")

    def test_a_write_above_the_action_level_is_refused(self):
        from services.runtime.tools.binding import check_mcp_tool_delegation

        assert "exceeds" in check_mcp_tool_delegation(
            "action", effects="write", tool_level="L4")

    def test_an_unknown_skill_type_is_refused_not_skipped(self):
        from services.runtime.tools.binding import check_mcp_tool_delegation

        assert "not registered" in check_mcp_tool_delegation(
            "ghost", effects="read", tool_level="L0")
