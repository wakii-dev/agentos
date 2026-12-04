"""Seeded records in the shared MCP mock (``tools/mcp_mock/records.py``) — E2E-3.

The kind chain needs "one Jira ticket per pilot use case, per tenant": the canned
``fixtures.default`` answered every poll with the same AMS-101, so the tenant scoping of
the W1 ticket trigger (fptshop polls ``project in (FADS)``) and the per-ticket hand-off
could not be observed. Records are DATA on the fixture (``records`` block) + a run-time
``POST /<server>/__records``; nothing seeded ⇒ the old answers, unchanged.
"""
from __future__ import annotations

import copy

import pytest

SERVER = "jira-confluence"


@pytest.fixture
def mock_pkg():
    import tools.mcp_mock as mock

    return mock


def _issue(mock_pkg) -> dict:
    tools = {t["name"]: t for t in mock_pkg.load_fixture(SERVER)["tools"]}
    return copy.deepcopy(tools["jira_get_issue"]["fixtures"]["default"])


def _record(mock_pkg, key: str, project: str) -> dict:
    issue = {**_issue(mock_pkg), "key": key}
    issue["fields"]["project_key"] = project
    return {"key": key, "project": project, "outputs": {
        "jira_search": {"key": key, "summary": f"Ticket {key}", "status": "To Do",
                        "priority": "High", "duedate": None,
                        "updated": "2026-10-25T09:00:00.000+0700", "assignee": None,
                        "reporter": "nv.mau02"},
        "jira_get_issue": issue}}


def _call(mock_pkg, state, tool, args):
    return mock_pkg.run_call(state, SERVER, tool, args, idempotency_key=None).output


def test_search_returns_only_the_projects_the_jql_names(mock_pkg):
    state = mock_pkg.MockState(SERVER)
    assert state.seed_records([_record(mock_pkg, "FADS-1", "FADS"),
                               _record(mock_pkg, "VADS-2", "VADS"),
                               _record(mock_pkg, "TADS-3", "TADS")]) == 3
    fptshop = _call(mock_pkg, state, "jira_search", {
        "jql": '(project in (FADS) AND statusCategory = "To Do") AND updated >= "2026-10-25 '
               '00:00" ORDER BY updated ASC'})
    assert [i["key"] for i in fptshop["issues"]] == ["FADS-1"] and fptshop["total"] == 1
    long_chau = _call(mock_pkg, state, "jira_search",
                      {"jql": "project in (TADS, 'VADS', LADS, ADS247)"})
    assert [i["key"] for i in long_chau["issues"]] == ["VADS-2", "TADS-3"]


def test_get_issue_answers_the_seeded_ticket_and_fails_loud_on_an_unknown_one(mock_pkg):
    state = mock_pkg.MockState(SERVER)
    state.seed_records([_record(mock_pkg, "VADS-2", "VADS")])
    assert _call(mock_pkg, state, "jira_get_issue", {"issue_key": "VADS-2"})["key"] == "VADS-2"
    with pytest.raises(mock_pkg.MockFixtureError, match="no seeded record"):
        _call(mock_pkg, state, "jira_get_issue", {"issue_key": "NOPE-1"})


def test_nothing_seeded_or_reset_keeps_the_canned_answers(mock_pkg):
    state = mock_pkg.MockState(SERVER)
    assert _call(mock_pkg, state, "jira_get_issue", {"issue_key": "X-1"})["key"] == "AMS-101"
    state.seed_records([_record(mock_pkg, "VADS-2", "VADS")])
    state.reset()
    assert state.stats()["records"] == 0
    assert [i["key"] for i in _call(mock_pkg, state, "jira_search", {"jql": "x"})["issues"]] \
        == ["AMS-101"]


def test_an_off_contract_or_unknown_tool_record_is_refused(mock_pkg):
    state = mock_pkg.MockState(SERVER)
    bad = _record(mock_pkg, "VADS-2", "VADS")
    del bad["outputs"]["jira_search"]["status"]
    with pytest.raises(mock_pkg.MockFixtureError, match="status"):
        state.seed_records([bad])
    rogue = _record(mock_pkg, "VADS-2", "VADS")
    rogue["outputs"] = {"jira_add_comment": {}}
    with pytest.raises(mock_pkg.MockFixtureError, match="does not read records"):
        state.seed_records([rogue])
    assert state.stats()["records"] == 0


def test_the_write_ledger_keeps_what_was_written(mock_pkg):
    """The chain asserts the ticket comment / labels — the ledger carries the arguments."""
    state = mock_pkg.MockState(SERVER)
    args = {"issue_key": "VADS-2", "comment_body": "Đã nhận ticket (dữ liệu mẫu)."}
    mock_pkg.run_call(state, SERVER, "jira_add_comment", args, idempotency_key="k")
    assert state.stats()["writes"][0]["arguments"] == args


def test_a_bad_records_declaration_breaks_the_fixture_contract(mock_pkg):
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    fixture = copy.deepcopy(mock_pkg.load_fixture(SERVER))
    search = next(t for t in fixture["tools"] if t["name"] == "jira_search")
    search["records"]["filter_argument"] = "not_an_input"
    with pytest.raises(FixtureContractError, match="not an input"):
        validate_fixture(fixture, expected_key=SERVER)


def test_a_record_may_fail_one_object_of_a_write_tool(mock_pkg):
    """#2724: a golden must fail ONE call of a write (the second ``update_customer``, the one for the right code):
    a record whose answer is a tool error fails that customer only; the other customer's record answers; the
    failed write is not counted as a write. A tool error is not a list item."""
    state = mock_pkg.MockState("rsa-vaccine")
    ok = {"updated_fields": ["tcqg_code"], "audit_ref": "AUD-MOCK-1"}
    assert state.seed_records([
        {"customer_code": "KH-A", "outputs": {"update_customer": ok}},
        {"customer_code": "KH-B", "outputs": {"update_customer": {"$tool_error": "upstream said no"}}}]) == 2

    def call(code, key):
        return mock_pkg.run_call(state, "rsa-vaccine", "update_customer",
                                 {"customer_code": code, "changes": {"tcqg_code": None}},
                                 idempotency_key=key, run_id="run-r")

    assert call("KH-A", "k1").output["updated_fields"] == ["tcqg_code"]
    with pytest.raises(mock_pkg.MockToolError, match="upstream said no"):
        call("KH-B", "k2")
    assert len(state.stats()["writes"]) == 1
    with pytest.raises(mock_pkg.MockFixtureError):  # a seeded record that is neither data nor an error stays rejected
        state.seed_records([{"customer_code": "KH-C", "outputs": {"update_customer": {"x": 1}}}])
