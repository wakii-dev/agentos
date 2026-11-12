"""ams-log-trace-multi-chain T-4/T-9 — the MCP mock picks a canned answer by SEVERAL
arguments, as pure data (``tools/mcp_mock/selectors.py``).

Red when reverted:
  * ``fixture_by_argument`` as a list keys ``fixture_overrides`` by the values joined with
    ``|``, most specific first, falling back to shorter prefixes down to the first argument;
  * a ``format: date-time`` value is read as a time (``+00:00`` ≡ ``Z``);
  * the one-argument string form is unchanged (value as given);
  * the contract refuses a list naming a non-input and a key with more parts than names;
  * ict-log-read HEAVY: the wide range of ``HEAVY-TIMEOUT-0001`` times out, its two halves
    answer (a bisect can succeed); summarize views page 2 is reached by ``after``.
Synthetic fixtures only.
"""
from __future__ import annotations

import pytest

import tools.mcp_mock as mock
from tools.mcp_mock.selectors import selector_keys, selector_problem

TIME = {"type": "string", "format": "date-time"}
ENTRY = {"fixture_by_argument": ["phrase", "from", "to"],
         "input_schema": {"properties": {"phrase": {"type": "string"}, "from": TIME,
                                         "to": TIME}}}


def test_keys_are_most_specific_first_and_stop_at_a_missing_argument():
    args = {"phrase": "P-1", "from": "2026-11-10T12:00:00+07:00", "to": "2026-11-10T05:10:00Z"}
    assert selector_keys(ENTRY, args) == [
        "P-1|2026-11-10T05:00:00Z|2026-11-10T05:10:00Z", "P-1|2026-11-10T05:00:00Z", "P-1"]
    assert selector_keys(ENTRY, {"phrase": "P-1", "to": "x"}) == ["P-1"]
    assert selector_keys(ENTRY, {}) == []


def test_the_one_argument_form_keeps_the_value_as_given():
    entry = {"fixture_by_argument": "code"}
    assert selector_keys(entry, {"code": 7}) == [7]
    assert selector_keys(entry, {}) == []
    assert selector_keys({}, {"code": "x"}) == []


@pytest.mark.parametrize("by,overrides,problem", [
    ("phrase", {}, None),
    (["phrase", "from"], {"P|2026-11-10T05:00:00Z": {}}, None),
    (["phrase", "nope"], {}, "'nope' is not an input"),
    ([], {}, "non-empty list"),
    (["phrase", "phrase"], {}, "distinct"),
    (["phrase"], {"P|x": {}}, "can never be picked"),
])
def test_the_contract_checks_the_selector(by, overrides, problem):
    tool = {**ENTRY, "fixture_by_argument": by, "fixture_overrides": overrides}
    found = selector_problem(tool)
    assert (found is None) if problem is None else (problem in (found or ""))


def _search(**args):
    # stage 2b: the search keys carry the scope (AD-14 tier A), as the workflow sends it
    return mock.resolve_output("ict-log-read", "searchRsaOrderLogs",
                               {"phrase": "HEAVY-TIMEOUT-0001", "scope": "actions", **args})


def test_heavy_timeout_only_for_the_wide_range_so_a_bisect_can_succeed():
    wide = _search(**{"from": "2026-11-10T05:00:00Z", "to": "2026-11-10T05:10:00+00:00"})
    assert "status: 504" in str(wide.get("$tool_error"))
    first = _search(**{"from": "2026-11-10T05:00:00Z", "to": "2026-11-10T05:05:00Z"})
    second = _search(**{"from": "2026-11-10T05:05:00Z", "to": "2026-11-10T05:10:00Z"})
    other = _search(**{"from": "2026-11-10T04:00:00Z", "to": "2026-11-10T06:00:00Z"})
    assert (first["total"], second["total"], other["total"]) == (3, 4, 7)
    assert {h["id"] for h in first["hits"]} | {h["id"] for h in second["hits"]} \
        == {h["id"] for h in other["hits"]}
    assert [h["status"] for h in second["hits"]].count(500) == 1


def test_summarize_views_page_two_is_reached_by_the_cursor():
    args = {"phrase": "HEAVY-0001", "from": "2026-11-10T01:00:00Z",
            "to": "2026-11-10T03:00:00Z"}
    first = mock.resolve_output("ict-log-read", "summarizeRsaOrderViews", args)
    second = mock.resolve_output("ict-log-read", "summarizeRsaOrderViews",
                                 {**args, "after": first["after"]})
    assert first["after"] == "HEAVY-0001:page-2" and "after" not in second
    assert len(first["groups"]) == 3 and len(second["groups"]) == 2


def test_every_fixture_still_honours_its_contract():
    for key in mock.server_keys():
        mock.validate_server(key)
