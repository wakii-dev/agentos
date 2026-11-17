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
