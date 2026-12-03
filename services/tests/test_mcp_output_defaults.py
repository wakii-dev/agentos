"""mcp_output_defaults.fill_declared_defaults (hr-07a AD-37): an absent property that
declares a ``default`` reads as it; nothing else changes."""

from services.runtime.tools.mcp_output_defaults import fill_declared_defaults

ROW = {"type": "object", "properties": {
    "code": {"type": "string"},
    "salary": {"type": ["number", "null"], "default": None},
    "tags": {"type": "array", "default": []}}}
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": ROW}}}


def test_absent_declared_defaults_are_filled_at_any_depth():
    out = fill_declared_defaults({"items": [{"code": "a"}, {"code": "b", "salary": 5}]}, SCHEMA)
    assert out == {"items": [{"code": "a", "salary": None, "tags": []},
                             {"code": "b", "salary": 5, "tags": []}]}


def test_a_present_value_is_kept_even_null_and_the_input_is_not_mutated():
    payload = {"items": [{"code": "a", "salary": None, "tags": ["x"]}]}
    assert fill_declared_defaults(payload, SCHEMA) is payload
    one = {"items": [{"code": "a"}]}
    out = fill_declared_defaults(one, SCHEMA)
    assert one == {"items": [{"code": "a"}]} and out is not one
    out["items"][0]["tags"].append("y")
    assert fill_declared_defaults({"items": [{"code": "b"}]}, SCHEMA)["items"][0]["tags"] == []


def test_no_default_declared_means_unchanged():
    schema = {"type": "object", "properties": {"code": {"type": "string"}}}
    payload = {"other": 1}
    assert fill_declared_defaults(payload, schema) is payload
    assert fill_declared_defaults([1, 2], {"items": {"type": "integer"}}) == [1, 2]
    assert fill_declared_defaults({"x": 1}, None) == {"x": 1}


def test_the_hub_contract_view_applies_it():
    from services.runtime.tools.mcp_wire import contract_view

    assert contract_view({"items": [{"code": "a"}]}, SCHEMA)["items"][0]["salary"] is None
