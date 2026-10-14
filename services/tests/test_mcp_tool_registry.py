"""Tests for WS 2.5 MCP Tool Registry — registration, lookup, versioning, ≥3 tools migrated."""
from __future__ import annotations

import json

import pytest

from services.runtime.tools.registry import ToolDescriptor, ToolRegistry
from services.runtime.tools.builtin_tools import register_builtin_tools


@pytest.fixture(autouse=True)
def reset_registry():
    """Reset singleton between tests."""
    ToolRegistry.reset()
    yield
    ToolRegistry.reset()


class TestToolDescriptor:
    def test_valid_descriptor(self):
        td = ToolDescriptor(
            name="test_tool",
            description="A test tool",
            version="1.0.0",
            input_schema={"type": "object", "properties": {}},
            output_schema={"type": "object", "properties": {}},
            risk_level="low",
            delegation_level="L0",
        )
        td.validate()  # Should not raise

    def test_invalid_name(self):
        td = ToolDescriptor(
            name="Invalid-Name",  # Not snake_case
            description="Bad",
            version="1.0.0",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            risk_level="low",
            delegation_level="L0",
        )
        with pytest.raises(Exception):
            td.validate()

    def test_invalid_risk_level(self):
        td = ToolDescriptor(
            name="test_tool",
            description="Bad risk",
            version="1.0.0",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            risk_level="extreme",  # Invalid
            delegation_level="L0",
        )
        with pytest.raises(Exception):
            td.validate()

    def test_to_dict(self):
        td = ToolDescriptor(
            name="my_tool",
            description="desc",
            version="2.1.0",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            risk_level="high",
            delegation_level="L3",
        )
        d = td.to_dict()
        assert d["name"] == "my_tool"
        assert d["version"] == "2.1.0"
        assert d["risk_level"] == "high"
        assert d["delegation_level"] == "L3"


class TestToolRegistry:
    def test_register_and_lookup(self):
        reg = ToolRegistry.get_instance()
        td = ToolDescriptor(
            name="sample_tool",
            description="Sample",
            version="1.0.0",
            input_schema={"type": "object", "properties": {}},
            output_schema={"type": "object", "properties": {}},
            risk_level="low",
            delegation_level="L0",
        )
        reg.register(td)
        found = reg.lookup("sample_tool")
        assert found is not None
        assert found.version == "1.0.0"

    def test_lookup_nonexistent(self):
        reg = ToolRegistry.get_instance()
        assert reg.lookup("no_such_tool") is None

    def test_versioning_latest(self):
        reg = ToolRegistry.get_instance()
        for ver in ["1.0.0", "1.1.0", "2.0.0"]:
            reg.register(ToolDescriptor(
                name="versioned_tool",
                description="Versioned",
                version=ver,
                input_schema={"type": "object", "properties": {}},
                output_schema={"type": "object", "properties": {}},
                risk_level="low",
                delegation_level="L0",
            ))
        # Latest should be 2.0.0
        found = reg.lookup("versioned_tool")
        assert found is not None
        assert found.version == "2.0.0"

    def test_lookup_specific_version(self):
        reg = ToolRegistry.get_instance()
        for ver in ["1.0.0", "2.0.0"]:
            reg.register(ToolDescriptor(
                name="multi_ver",
                description="Multi",
                version=ver,
                input_schema={"type": "object", "properties": {}},
                output_schema={"type": "object", "properties": {}},
                risk_level="low",
                delegation_level="L0",
            ))
        found = reg.lookup("multi_ver", version="1.0.0")
        assert found is not None
        assert found.version == "1.0.0"

    def test_list_tools(self):
        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        tools = reg.list_tools()
        assert len(tools) >= 3

    def test_emit_descriptors_json(self):
        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        json_str = reg.emit_descriptors_json()
        parsed = json.loads(json_str)
        assert isinstance(parsed, list)
        assert len(parsed) >= 3


class TestBuiltinToolsMigrated:
    """Verify ≥3 existing tools are migrated to MCP format."""

    def test_http_fetch_registered(self):
        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        tool = reg.lookup("http_fetch")
        assert tool is not None
        assert tool.risk_level == "medium"
        assert tool.delegation_level == "L1"
        assert "url" in tool.input_schema["properties"]

    def test_db_query_registered(self):
        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        tool = reg.lookup("db_query")
        assert tool is not None
        assert tool.risk_level == "medium"
        assert "tenant_id" in tool.input_schema["required"]

    def test_redact_text_registered(self):
        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        tool = reg.lookup("redact_text")
        assert tool is not None
        assert tool.risk_level == "low"
        assert tool.delegation_level == "L0"

    def test_all_descriptors_valid(self):
        """All builtin tools pass MCP schema validation."""
        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        for tool_dict in reg.list_tools():
            td = ToolDescriptor(**tool_dict)
            td.validate()  # Should not raise
