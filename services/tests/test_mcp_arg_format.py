"""R-3: schema-driven date rendering before validation and the canonical wire door."""
from __future__ import annotations

import json

import pytest

from services.runtime.tools import mcp_client_hub, mcp_policy
from services.runtime.tools.mcp_arg_format import (
    DATE_FORMAT_KEY,
    LIST_SEPARATOR_KEY,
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


# ── AD-21: x-agentos-list-separator (a list argument joined for a string-only tool) ──


def _list_schema(sep=",", kind="string"):
    return {"type": "object", "required": ["employeeCodes"], "properties": {
        "employeeCodes": {"type": kind, "minLength": 1, LIST_SEPARATOR_KEY: sep},
    }}


def test_list_is_joined_in_a_new_dict_without_mutation():
    codes = ["NV-A", "NV-B", "NV-C"]
    arguments = {"employeeCodes": codes, "other": "unchanged"}
    rendered = render_arguments(arguments, _list_schema())
    assert rendered == {"employeeCodes": "NV-A,NV-B,NV-C", "other": "unchanged"}
    assert arguments["employeeCodes"] is codes and codes == ["NV-A", "NV-B", "NV-C"]
    assert LIST_SEPARATOR_KEY == "x-agentos-list-separator"


def test_single_element_list_and_multi_char_separator():
    assert render_arguments({"employeeCodes": ["NV-A"]}, _list_schema()) == {
        "employeeCodes": "NV-A"}
    assert render_arguments({"employeeCodes": ["a", "b"]}, _list_schema(" | ")) == {
        "employeeCodes": "a | b"}


def test_empty_list_fails_loud_instead_of_sending_an_empty_string():
    with pytest.raises(ArgumentFormatError, match="employeeCodes"):
        render_arguments({"employeeCodes": []}, _list_schema())


@pytest.mark.parametrize("bad", [None, 7, 1.5, True, ["NV-A"], {"code": "NV-A"}, "", "  "])
def test_bad_element_fails_loud_without_echoing_the_list(bad):
    with pytest.raises(ArgumentFormatError, match="employeeCodes") as err:
        render_arguments({"employeeCodes": ["NV-SECRET-1", bad]}, _list_schema())
    assert "NV-SECRET-1" not in str(err.value)


def test_element_containing_the_separator_fails_loud():
    with pytest.raises(ArgumentFormatError, match="employeeCodes.*separator"):
        render_arguments({"employeeCodes": ["NV-A", "NV-B,NV-C"]}, _list_schema())


@pytest.mark.parametrize(("sep", "kind"), [
    ("", "string"), (None, "string"), (1, "string"), ([","], "string"),
    (",", "array"), (",", ["string", "null"]), (",", None),
])
def test_invalid_list_annotation_is_a_configuration_error_even_when_argument_missing(sep, kind):
    for arguments in ({"employeeCodes": ["NV-A"]}, {"employeeCodes": "NV-A"}, {}):
        with pytest.raises(ArgumentFormatError, match="employeeCodes.*configuration"):
            render_arguments(arguments, _list_schema(sep, kind))


@pytest.mark.parametrize("value", ["NV-A,NV-B", "NV-A", "", None, 7, {"a": 1}])
def test_string_or_other_values_are_left_as_is(value):
    assert render_arguments({"employeeCodes": value}, _list_schema()) == {"employeeCodes": value}


def test_absent_list_argument_is_not_added():
    assert render_arguments({"other": ["x"]}, _list_schema()) == {"other": ["x"]}


@pytest.mark.asyncio
async def test_hub_joins_before_validation_and_sends_the_joined_string(hub_db, captured):
    _set_schema(hub_db, {**_list_schema(), "additionalProperties": False})
    arguments = {"employeeCodes": ["NV-A", "NV-B"]}
    await _call(hub_db, arguments=arguments)
    assert [c["json_body"] for c in captured] == [{"employeeCodes": "NV-A,NV-B"}]
    assert arguments["employeeCodes"] == ["NV-A", "NV-B"]


@pytest.mark.asyncio
async def test_hub_maps_a_list_rendering_error_to_schema_without_network(hub_db, captured):
    _set_schema(hub_db, _list_schema())
    with pytest.raises(mcp_client_hub.McpCallError, match="employeeCodes") as err:
        await _call(hub_db, arguments={"employeeCodes": []})
    assert err.value.reason == "schema"
    assert captured == []


# ── every other path that sends MCP arguments renders them as the hub does ──


def test_golden_fake_engine_sends_rendered_arguments_to_the_mock():
    from services.tests._golden_fake_engine import GoldenMocks

    mocks = GoldenMocks({"lc-leave-request": "http://mock.test/lc-leave-request"})
    mocks.run("lc-leave-request", "createLeaveRequest",
              {"leaveTypeCode": "ODY", "startDate": "2026-11-03", "endDate": "2026-11-04",
               "reasonOff": "việc gia đình"}, key="K-1")
    written = mocks.state("lc-leave-request").stats()["writes"][0]["arguments"]
    assert (written["startDate"], written["endDate"]) == ("03/11/2026", "04/11/2026")


def test_contract_trial_sends_rendered_arguments_to_the_mock():
    import copy
    from types import SimpleNamespace

    import tools.mcp_mock as real
    from services.runtime.skills.contract_trial import contract_trial
    from services.tests._dwf_library_support import entry_by_id

    class _Sent(Exception):
        pass

    def load_fixture(server):
        data = copy.deepcopy(real.load_fixture(server))
        for tool in data["tools"]:
            if tool["name"] == "jira_get_issue":
                tool["input_schema"]["properties"]["issue_key"] = {
                    "type": "string", "format": "date", DATE_FORMAT_KEY: "dd/MM/yyyy"}
        return data

    sent: list[dict] = []

    def run_call(state, server, tool, arguments, **_):
        sent.append(arguments)
        raise _Sent

    fake = SimpleNamespace(load_fixture=load_fixture, MockState=real.MockState,
                           run_call=run_call)
    with pytest.raises(_Sent):
        contract_trial(fake, entry_by_id("mcp_jira_confluence_jira_get_issue"))
    assert sent == [{"issue_key": "01/10/2026"}]
