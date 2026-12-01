"""#2597 (spec ams-sr-05-1-go-live AD-22): an OPTIONAL argument whose run-time value is ``null``
is LEFT OUT of the call — the run-time twin of ``skill_library.apply_params`` (an absent optional
parameter is left out at install). A ``${…?}`` binding that resolves to nothing keeps its key
with ``None`` (``workflow_resolve._resolve``), so without this rule the tool's own input schema
refuses the call (a string property is not ``null``) and a shop with no short name is never
written. A REQUIRED ``null`` is still refused, and a property whose schema admits ``null`` is
still sent. Generic: reads only ``required`` + ``properties[*]`` of the stored input schema."""
from __future__ import annotations

import jsonschema
import pytest

from services.runtime.tools import mcp_client_hub as hub
from services.runtime.tools.mcp_args_check import call_is_final, checked_arguments

SCHEMA = {
    "type": "object", "required": ["code"], "additionalProperties": False,
    "properties": {
        "code": {"type": "string", "minLength": 1},
        "shortName": {"type": "string"},
        "isGDP": {"type": "boolean"},
        "shopType": {"type": "array", "items": {"type": "string"}},
        "note": {"type": ["string", "null"]},
        "memo": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "legacy": {"type": "string", "nullable": True},
        "free": {},
    },
}


def _validate(arguments):
    try:
        jsonschema.validate(arguments, SCHEMA)
    except jsonschema.ValidationError as exc:
        raise hub.McpCallError(f"schema: {exc.message}", reason="schema") from exc


def test_a_null_optional_argument_is_left_out_of_the_call():
    out = checked_arguments({"code": "89903", "shortName": None, "isGDP": None,
                             "shopType": None}, SCHEMA, _validate)
    assert out == {"code": "89903"}


def test_a_given_optional_value_is_sent_unchanged_false_and_empty_included():
    args = {"code": "89903", "shortName": "", "isGDP": False, "shopType": ["F"]}
    assert checked_arguments(dict(args), SCHEMA, _validate) == args


def test_a_null_required_argument_is_still_refused_and_final():
    with pytest.raises(hub.McpCallError) as err:
        checked_arguments({"code": None, "shortName": None}, SCHEMA, _validate)
    assert err.value.reason == "schema" and call_is_final(err.value)


@pytest.mark.parametrize("name", ["note", "memo", "legacy", "free"])
def test_a_null_is_still_sent_where_the_schema_admits_it(name):
    out = checked_arguments({"code": "89903", name: None}, SCHEMA, lambda a: None)
    assert name in out and out[name] is None


def test_an_undeclared_null_argument_is_left_for_the_schema_to_judge():
    with pytest.raises(hub.McpCallError):
        checked_arguments({"code": "89903", "unknown": None}, SCHEMA, _validate)


def test_the_callers_arguments_are_not_mutated():
    args = {"code": "89903", "shortName": None}
    checked_arguments(args, SCHEMA, _validate)
    assert args == {"code": "89903", "shortName": None}
