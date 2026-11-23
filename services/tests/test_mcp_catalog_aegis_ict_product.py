"""ams-inc-02-3-aegis AD-9: the two ICT product mocks publish the aegis wire."""
import pytest


@pytest.mark.parametrize(("server", "tools", "tool", "arg", "optional"), [
    ("ict-product-read", {"getProductVariant", "getProductImages", "getProductDescription", "getProductPromotions",
                          "getProductAttributes"},
     "getProductVariant", "slug", {"channel"}),
    ("ict-product-search", {"getProductsBySkus"}, "getProductsBySkus", "sku", set()),
])
def test_ict_product_mocks_publish_the_aegis_wire(server, tools, tool, arg, optional):
    """Both servers are aegis-shaped (no annotations / outputSchema on the wire, served at
    /mcp/<server>, outside the agentos-mcps contract); every tool takes its one required
    argument plus the optional ones (aegis !318: `channel` = header order-channel, enum [web],
    default web, on every ict-product-read tool), and a misspelt one fails on the mock."""
    import jsonschema
    from tools import mcp_mock
    wire = mcp_mock.wire_config(server)
    assert (wire["annotations"], wire["output_schema"], wire["mcp_path"]) == (
        False, False, f"/mcp/{server}")
    assert server not in mcp_mock.contract_server_keys()
    served = {t["name"]: t for t in mcp_mock.wire_tools(server)}
    assert set(served) == tools
    for name, entry in served.items():
        expected_req = "code" if name == "getProductPromotions" else arg
        assert (set(entry["inputSchema"]["properties"]), entry["inputSchema"]["required"]) == (
            {expected_req} | optional, [expected_req]), name
        assert "annotations" not in entry and "outputSchema" not in entry
    mcp_mock.validate_arguments(server, tool, {arg: "x"})
    for bad in ({}, {arg.upper(): "x"}):
        with pytest.raises(jsonschema.ValidationError):
            mcp_mock.validate_arguments(server, tool, bad)


def test_ict_product_read_channel_is_an_enum_with_web_as_the_only_word():
    """The channel is picked from an approved list: the default and `web` pass, any other word
    (or a non-string) fails on the mock, as the aegis template answers `invalid argument channel`."""
    import jsonschema
    from tools import mcp_mock
    for tool in ("getProductVariant", "getProductImages", "getProductDescription"):
        mcp_mock.validate_arguments("ict-product-read", tool, {"slug": "x", "channel": "web"})
        for bad in ("app", "1", 1):
            with pytest.raises(jsonschema.ValidationError):
                mcp_mock.validate_arguments("ict-product-read", tool, {"slug": "x", "channel": bad})
