"""R-3: schema-driven date rendering before validation and the canonical wire door."""
from __future__ import annotations

import json

import pytest

from services.runtime.tools import mcp_client_hub, mcp_policy
from services.runtime.tools.mcp_arg_format import (
    DATE_FORMAT_KEY,
    ArgumentFormatError,
    render_arguments,
)
from services.tests.test_mcp_client_hub import (
    TENANT,
    _call,
    captured as captured,
    hub_db as hub_db,
)


def _schema(fmt="dd/MM/yyyy"):
    return {"type": "object", "required": ["employee_id"], "properties": {
        "employee_id": {"type": "string"},
        "startDate": {"type": "string", "format": "date", DATE_FORMAT_KEY: fmt,
                      "pattern": r"^\d{2}/\d{2}/\d{4}$"},
    }}


def test_iso_is_rendered_in_a_new_dict_without_mutation():
    arguments = {"startDate": "2026-11-03", "other": "unchanged"}
    rendered = render_arguments(arguments, _schema())
    assert rendered == {"startDate": "03/11/2026", "other": "unchanged"}
    assert rendered is not arguments
    assert arguments["startDate"] == "2026-11-03"
    assert DATE_FORMAT_KEY == "x-agentos-date-format"


@pytest.mark.parametrize("value", ["03/11/2026", "29/02/2024"])
def test_already_formatted_is_kept(value):
    assert render_arguments({"startDate": value}, _schema()) == {"startDate": value}


@pytest.mark.parametrize("value", [
    "garbage", "31/02/2026", "2026-02-29", "20261103", "2026-W45-2",
    "3/11/2026", "2026-11-03T00:00:00", "", " 03/11/2026",
])
def test_bad_dates_fail_loud_without_echoing_the_value(value):
    with pytest.raises(ArgumentFormatError, match="startDate") as err:
        render_arguments({"startDate": value}, _schema())
    assert value not in str(err.value) if value else True


@pytest.mark.parametrize("fmt", ["unknown", "", None, 123, []])
def test_unknown_format_is_a_configuration_error_even_when_argument_missing(fmt):
    for arguments in ({"startDate": "2026-11-03"}, {}):
        with pytest.raises(ArgumentFormatError, match="startDate.*configuration"):
            render_arguments(arguments, _schema(fmt))


def test_unannotated_property_is_untouched():
    schema = {"properties": {"startDate": {"type": "string", "format": "date"}}}
    assert render_arguments({"startDate": "garbage"}, schema) == {"startDate": "garbage"}


def test_missing_argument_is_not_added():
    assert render_arguments({"other": "2026-11-03"}, _schema()) == {"other": "2026-11-03"}


@pytest.mark.parametrize("value", [None, 123, ["2026-11-03"]])
def test_non_string_is_left_to_schema_validation(value):
    assert render_arguments({"startDate": value}, _schema()) == {"startDate": value}


@pytest.mark.parametrize(("fmt", "value"), [
    ("dd-MM-yyyy", "03-11-2026"), ("dd.MM.yyyy", "03.11.2026"),
    ("yyyy-MM-dd", "2026-11-03"), ("yyyy/MM/dd", "2026/11/03"),
    ("MM/dd/yyyy", "11/03/2026"), ("M/d/yyyy", "11/3/2026"),
    ("d/M/yyyy", "3/11/2026"), ("yyyy-MM", "2026-11"), ("MM/yyyy", "11/2026"),
])
def test_known_format_vocabulary_renders_and_round_trips(fmt, value):
    schema = _schema(fmt)
    assert render_arguments({"startDate": "2026-11-03"}, schema) == {"startDate": value}
    assert render_arguments({"startDate": value}, schema) == {"startDate": value}


def _set_schema(conn, schema):
    conn.execute("UPDATE mcp_server_tools SET input_schema = %s::jsonb WHERE tenant_id = %s",
                 (json.dumps(schema), TENANT))
    conn.commit()
    mcp_policy.invalidate_policy_cache()


@pytest.mark.asyncio
async def test_hub_formats_before_validation_and_sends_rendered_arguments(hub_db, captured):
    _set_schema(hub_db, _schema())
    arguments = {"employee_id": "finance.lead", "startDate": "2026-11-03"}
    await _call(hub_db, arguments=arguments)
    assert len(captured) == 1
    assert captured[0]["json_body"] == {
        "employee_id": "finance.lead", "startDate": "03/11/2026"}
    assert arguments["startDate"] == "2026-11-03"


@pytest.mark.asyncio
@pytest.mark.parametrize(("value", "fmt"), [("garbage", "dd/MM/yyyy"),
                                           ("2026-11-03", "unknown")])
async def test_hub_maps_rendering_errors_to_schema_without_network(hub_db, captured, value, fmt):
    _set_schema(hub_db, _schema(fmt))
    with pytest.raises(mcp_client_hub.McpCallError, match="startDate") as err:
        await _call(hub_db, arguments={"employee_id": "finance.lead", "startDate": value})
    assert err.value.reason == "schema"
    assert captured == []
