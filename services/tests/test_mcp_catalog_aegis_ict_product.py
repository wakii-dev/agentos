"""ams-inc-02-3-aegis AD-9: the two ICT product mocks publish the aegis wire."""
import pytest


@pytest.mark.parametrize(("server", "tools", "tool", "arg"), [
    ("ict-product-read", {"getProductVariant", "getProductImages", "getProductDescription"},
     "getProductVariant", "slug"),
    ("ict-product-search", {"getProductsBySkus"}, "getProductsBySkus", "sku"),
])
def test_ict_product_mocks_publish_the_aegis_wire(server, tools, tool, arg):
    """Both servers are aegis-shaped (no annotations / outputSchema on the wire, served at
    /mcp/<server>, outside the agentos-mcps contract); every tool takes exactly its one
    required argument and a misspelt one fails on the mock."""
    import jsonschema
    from tools import mcp_mock
    wire = mcp_mock.wire_config(server)
    assert (wire["annotations"], wire["output_schema"], wire["mcp_path"]) == (
        False, False, f"/mcp/{server}")
    assert server not in mcp_mock.contract_server_keys()
    served = {t["name"]: t for t in mcp_mock.wire_tools(server)}
    assert set(served) == tools
    for name, entry in served.items():
        assert (set(entry["inputSchema"]["properties"]), entry["inputSchema"]["required"]) == (
            {arg}, [arg]), name
        assert "annotations" not in entry and "outputSchema" not in entry
    mcp_mock.validate_arguments(server, tool, {arg: "x"})
    for bad in ({}, {arg.upper(): "x"}):
        with pytest.raises(jsonschema.ValidationError):
            mcp_mock.validate_arguments(server, tool, bad)
