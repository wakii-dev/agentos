"""Tests for tool display metadata — teams-new-ux R-5 (Issue 5).

The :class:`ToolDescriptor` gains two optional, backward-compatible fields:
``display_name`` (a human-friendly Vietnamese label) and ``category`` (a UI
grouping key). They flow through ``to_dict()`` only when set, round-trip back
through ``__init__``, pass MCP-schema validation, and surface on the REST
catalog (``GET /v1/tools``) so the FE tool picker can render friendly labels.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.tools.registry import ToolDescriptor, ToolRegistry


@pytest.fixture(autouse=True)
def reset_registry():
    """Reset the registry singleton around each test (it is a process global)."""
    ToolRegistry.reset()
    yield
    ToolRegistry.reset()


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str = "builder.finance") -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


class TestToolDescriptorMetadata:
    def test_to_dict_carries_display_name_and_category_when_set(self):
        td = ToolDescriptor(
            name="friendly_tool",
            description="desc",
            version="1.0.0",
            input_schema={"type": "object", "properties": {}},
            output_schema={"type": "object", "properties": {}},
            risk_level="low",
            delegation_level="L0",
            display_name="Công cụ thân thiện",
            category="data",
        )
        d = td.to_dict()
        assert d["display_name"] == "Công cụ thân thiện"
        assert d["category"] == "data"

    def test_to_dict_omits_metadata_when_unset_backward_compatible(self):
        # A legacy descriptor without the new fields must not gain new keys —
        # existing consumers (and the MCP _meta shape) stay byte-for-byte stable.
        td = ToolDescriptor(
            name="legacy_tool",
            description="desc",
            version="1.0.0",
            input_schema={"type": "object", "properties": {}},
            output_schema={"type": "object", "properties": {}},
            risk_level="low",
            delegation_level="L0",
        )
        d = td.to_dict()
        assert "display_name" not in d
        assert "category" not in d

    def test_metadata_passes_mcp_schema_validation(self):
        # additionalProperties:false in the MCP schema means the new keys must be
        # declared there too — validate() must accept a descriptor carrying them.
        td = ToolDescriptor(
            name="validated_tool",
            description="desc",
            version="1.0.0",
            input_schema={"type": "object", "properties": {}},
            output_schema={"type": "object", "properties": {}},
            risk_level="low",
            delegation_level="L0",
            display_name="Đã kiểm tra",
            category="security",
        )
        td.validate()  # must not raise

    def test_round_trip_through_to_dict_and_init(self):
        # test_mcp_tool_registry.test_all_descriptors_valid does ToolDescriptor(**to_dict());
        # the metadata keys must round-trip cleanly back through __init__.
        td = ToolDescriptor(
            name="round_trip",
            description="desc",
            version="1.0.0",
            input_schema={"type": "object", "properties": {}},
            output_schema={"type": "object", "properties": {}},
            risk_level="low",
            delegation_level="L0",
            display_name="Vòng lặp",
            category="data",
        )
        rebuilt = ToolDescriptor(**td.to_dict())
        assert rebuilt.display_name == "Vòng lặp"
        assert rebuilt.category == "data"
        rebuilt.validate()


class TestBuiltinToolMetadata:
    def test_builtins_have_vietnamese_display_name_and_category(self):
        from services.runtime.tools.builtin_tools import register_builtin_tools

        reg = ToolRegistry.get_instance()
        register_builtin_tools(reg)
        by_name = {t["name"]: t for t in reg.list_tools()}

        assert by_name["http_fetch"]["display_name"] == "Tải dữ liệu từ URL"
        assert by_name["http_fetch"]["category"] == "data"
        assert by_name["db_query"]["display_name"] == "Truy vấn cơ sở dữ liệu"
        assert by_name["db_query"]["category"] == "data"
        assert by_name["redact_text"]["display_name"] == "Ẩn dữ liệu nhạy cảm"
        assert by_name["redact_text"]["category"] == "security"


class TestRestCatalogSurfacesMetadata:
    def test_v1_tools_returns_display_name_and_category(self, client):
        resp = client.get("/v1/tools", headers=_hdr())
        assert resp.status_code == 200
        tools = {t["name"]: t for t in resp.json()["tools"]}
        # Builtins are lazily seeded by the catalog accessor.
        assert tools["http_fetch"]["display_name"] == "Tải dữ liệu từ URL"
        assert tools["http_fetch"]["category"] == "data"
        assert tools["redact_text"]["display_name"] == "Ẩn dữ liệu nhạy cảm"
        assert tools["redact_text"]["category"] == "security"
