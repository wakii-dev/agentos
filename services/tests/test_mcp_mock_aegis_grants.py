"""aegis grant writes on the mock (spec mcp-aegis-jira-confluence; #2167 R-2/R-21).

Split from test_mcp_mock_contract.py (size budget, #2167 A-4): the grants are writes the
mock records, and a user space grant is reflected — one space.read item per write of the
same run — in the all-space permission read a verifying workflow does next.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_mcp_mock_contract import USER_OK, mock_pkg  # noqa: F401 (fixture)

SPACE_READ = {"operation": {"targetType": "space", "operationKey": "read"},
              "subject": {"type": "user", "userKey": "8a80mockuserkey0090001"}}


def test_aegis_grants_are_recorded_as_writes(mock_pkg):  # noqa: F811
    """Role add / group add / user space grant are writes the mock records (with their
    arguments and an audit ref); a read beside them records nothing."""
    calls = [("jira-admin", "jira_add_user_to_project_role",
              {"project_key": "TADS", "role_id": "10001", "username": USER_OK}),
             ("jira-admin", "jira_add_user_to_group",
              {"group": "tads-members", "username": USER_OK}),
             ("confluence-admin", "confluence_add_user_to_group",
              {"username": USER_OK, "group": "tads-space-readers"}),
             ("confluence-admin", "confluence_grant_user_space_permissions",
              {"space_key": "MAUSPACE", "user_key": "8a80mockuserkey0090001",
               "operations": [{"targetType": "space", "operationKey": "read"}]})]
    for server, tool, args in calls:
        state = mock_pkg.MockState(server)
        outcome = mock_pkg.run_call(state, server, tool, args, idempotency_key=None)
        assert outcome.audit_ref
        (write,) = state.stats()["writes"]
        assert write["tool"] == f"{server}.{tool}" and write["arguments"] == args
    role = mock_pkg.resolve_output("jira-admin", "jira_add_user_to_project_role",
                                   calls[0][2])
    assert USER_OK in role["actors"]
    reader = mock_pkg.MockState("jira")
    mock_pkg.run_call(reader, "jira", "jira_get_issue", {"issue_key": "TADS-9001"},
                      idempotency_key=None)
    assert reader.stats()["writes"] == []


def test_a_user_space_grant_is_read_back_by_the_same_run_only(mock_pkg):  # noqa: F811
    """R-21 reflects (fixture DATA): after a grant on MAUSPACE in run R, R's permission read
    lists the user's space.read; another run, another space or the not_reflected mode (the
    204 + unchanged read-back branch) does not."""
    from tools.mcp_mock.reflects import forget_servers

    forget_servers({"confluence-admin"})
    args = {"space_key": "MAUSPACE", "user_key": "8a80mockuserkey0090001",
            "operations": [{"targetType": "space", "operationKey": "read"}]}

    def read(space, run):
        return mock_pkg.run_call(mock_pkg.MockState("confluence"), "confluence",
                                 "confluence_get_space_permissions", {"space_key": space},
                                 idempotency_key=None, run_id=run).output["permissions"]

    assert SPACE_READ not in read("MAUSPACE", "run_g1")
    writer = mock_pkg.MockState("confluence-admin")
    mock_pkg.run_call(writer, "confluence-admin", "confluence_grant_user_space_permissions",
                      args, idempotency_key="k1", run_id="run_g1")
    assert SPACE_READ in read("MAUSPACE", "run_g1")
    assert SPACE_READ not in read("MAUSPACE", "run_g2") + read("TADS", "run_g1")
    quiet = mock_pkg.MockState("confluence-admin")
    quiet.set_mode("confluence-admin.confluence_grant_user_space_permissions", "not_reflected")
    mock_pkg.run_call(quiet, "confluence-admin", "confluence_grant_user_space_permissions",
                      args, idempotency_key="k2", run_id="run_g3")
    assert SPACE_READ not in read("MAUSPACE", "run_g3")
    forget_servers({"confluence-admin"})


#: aegis #307 fix3 (MR !313) exact response.select of the two page-restriction reads, as key
#: trees: the mock answers only what the projection keeps (no email/displayName/_links/type).
_COLL = lambda item: {"results": item, "start": None, "size": None, "limit": None}  # noqa: E731
_RESTR = {"user": _COLL({"username": None, "userKey": None}), "group": _COLL({"name": None})}
_SELECTS = {"confluence_get_page_read_restrictions": {"operation": None, "restrictions": _RESTR},
            "confluence_get_page_relevant_view_restrictions": {"viewContentRestrictions": _COLL(
                {"operation": None, "restrictions": _RESTR})}}


def _off_select(value, shape, where=""):
    if isinstance(value, list):
        return [p for v in value for p in _off_select(v, shape, where + "[]")]
    if shape is None or not isinstance(value, dict):
        return [] if shape is None else [where]
    off = [f"{where}.{k}" for k in value if k not in shape]
    if set(shape) == {"results", "start", "size", "limit"} and value.get("results"):
        off += [f"{where}.{k}?" for k in ("start", "size", "limit") if k not in value]
    return off + [p for k, v in value.items() if k in shape
                  for p in _off_select(v, shape[k], f"{where}.{k}")]


@pytest.mark.parametrize("tool", sorted(_SELECTS))
def test_page_restriction_answers_mirror_the_final_aegis_select(mock_pkg, tool):
    entry = next(t for t in mock_pkg.load_fixture("confluence")["tools"] if t["name"] == tool)
    answers = [entry["fixtures"]["default"], *entry["fixture_overrides"].values()]
    assert [p for a in answers for p in _off_select(a, _SELECTS[tool])] == []
    assert any("size" in json.dumps(a) and '"results": [{' in json.dumps(a) for a in answers)


# ── #2352: a tool-error answer may carry its contract code ($tool_error_code) ──────────────
# The aegis gateway's refusal of a use case without the Console grant is what AgentOS raises as
# ``mcp_gateway_deny.gateway_refusal`` (403 ⇒ code ``forbidden``). The mock answers that text as a
# tool error; with ``$tool_error_code`` the code travels like the real one, so the hub (and the
# golden engine, which reads the answer through the hub's own ``mcp_wire.tool_output``) records
# ``forbidden`` ⇒ ``run_faults.classify`` = business ⇒ nothing is held (spec
# approvals-rejected-block-failed-runs R-3). Red when reverted: drop the code from the fixture
# (or from ``MockToolError`` / ``GoldenMocks.run``) ⇒ ``code=""`` ⇒ system ⇒ the hand-off is held.

EINV, EINV_TOOL = "ict-einvoice-read", "getEInvoiceByTransCode"
GRANT_REVOKED = "__grant_revoked__"


def test_the_codes_a_tool_error_may_carry_are_the_hubs():
    from services.runtime.workflow_step_policy import MCP_CALL_CODES
    from tools.mcp_mock.contract import TOOL_ERROR_CODES

    assert TOOL_ERROR_CODES == set(MCP_CALL_CODES)


def test_the_gateway_refusal_code_is_the_one_the_fixture_declares(mock_pkg):  # noqa: F811
    """The fixture states what ``gateway_refusal`` records for an aegis 403."""
    from services.runtime.tools.http_gateway import HttpFetchResult
    from services.runtime.tools.mcp_gateway_deny import gateway_refusal

    real = gateway_refusal(HttpFetchResult(status_code=403, body=b""))
    for tool in ("getEInvoiceByTransCode", "getTempEInvoiceByTransCode"):
        entry = next(t for t in mock_pkg.load_fixture(EINV)["tools"] if t["name"] == tool)
        assert entry["fixtures"][GRANT_REVOKED]["$tool_error_code"] == real.code == "forbidden"


@pytest.mark.parametrize("answer, problem", [
    ({"$tool_error": "x", "$tool_error_code": "made_up"}, "must be one of"),
    ({"$tool_error_code": "forbidden"}, "needs a non-empty"),
    ({"$tool_error": "  ", "$tool_error_code": "forbidden"}, "needs a non-empty"),
    ({"$tool_error": "x", "$tool_error_code": "forbidden", "extra": 1}, "needs a non-empty"),
])
def test_a_tool_error_code_outside_the_contract_fails_the_fixture(mock_pkg, answer,  # noqa: F811
                                                                  problem):
    import copy

    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    data = copy.deepcopy(mock_pkg.load_fixture(EINV))
    validate_fixture(copy.deepcopy(data), expected_key=EINV)  # the shipped file is valid
    data["tools"][0]["fixtures"][GRANT_REVOKED] = answer
    with pytest.raises(FixtureContractError, match=problem):
        validate_fixture(data, expected_key=EINV)


def test_the_mock_raises_the_declared_code_and_none_without_one(mock_pkg):  # noqa: F811
    state = mock_pkg.MockState(EINV)
    state.set_mode(f"{EINV}.{EINV_TOOL}", GRANT_REVOKED)
    with pytest.raises(mock_pkg.MockToolError) as err:
        mock_pkg.run_call(state, EINV, EINV_TOOL, {"orderCode": "ICT-MOCK-0201"},
                          idempotency_key=None)
    assert err.value.code == "forbidden" and "not allowed on tools" in err.value.text
    state.set_mode(f"{EINV}.{EINV_TOOL}", "__error__")       # bare aegis text: no code
    with pytest.raises(mock_pkg.MockToolError) as bare:
        mock_pkg.run_call(state, EINV, EINV_TOOL, {"orderCode": "ICT-MOCK-0201"},
                          idempotency_key=None)
    assert bare.value.code is None


def _engine_call(monkeypatch, *, with_code: bool):
    """The golden engine's read of the revoked-grant answer, into its fault ledger."""
    import tools.mcp_mock as pkg
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests._golden_fake_engine import GoldenMocks
    from services.tests._golden_fake_faults import FaultLedger

    if not with_code:  # the fixture as it was before #2352
        original = pkg.load_fixture

        def bare(server_key):
            doc = original(server_key)
            for tool in doc["tools"] if server_key == EINV else ():
                (tool.get("fixtures") or {}).get(GRANT_REVOKED, {}).pop("$tool_error_code", None)
            return doc

        monkeypatch.setattr(pkg, "load_fixture", bare)
    mocks = GoldenMocks({EINV: "http://mcp-mock-einv.test"})
    mocks.state(EINV).set_mode(f"{EINV}.{EINV_TOOL}", GRANT_REVOKED)
    ledger = FaultLedger("fptshop")
    inputs = {"server": EINV, "tool": EINV_TOOL, "compiled_effects": "read"}
    with pytest.raises(McpCallError) as err:
        ledger.call("run_g2", "s02a_einvoice", inputs, lambda: mocks.run(
            EINV, EINV_TOOL, {"orderCode": "ICT-MOCK-0201"}, key=None, tenant="fptshop",
            run_id="run_g2"))
    return err.value, ledger


def test_the_engine_records_the_declared_code_so_nothing_is_held(monkeypatch):
    from services.runtime import run_faults as rf

    exc, ledger = _engine_call(monkeypatch, with_code=True)
    assert (exc.code, rf.classify(exc.reason, exc.code)) == ("forbidden", rf.BUSINESS)
    assert "not allowed on tools" in str(exc)                 # the text the pack labels by
    [row] = ledger.rows
    assert (row["error_reason"], row["error_code"]) == (exc.reason, "forbidden")
    ledger.hold_handoff("run_g2")                             # a business answer: hands on


def test_without_the_code_the_same_answer_is_a_system_fault_and_holds(monkeypatch):
    from services.runtime import run_faults as rf
    from services.runtime.triggers.targets import SpawnRefused

    exc, ledger = _engine_call(monkeypatch, with_code=False)
    assert (exc.code, rf.classify(exc.reason, exc.code)) == ("", rf.SYSTEM)
    with pytest.raises(SpawnRefused) as held:
        ledger.hold_handoff("run_g2")
    assert held.value.code == rf.HELD_CODE
