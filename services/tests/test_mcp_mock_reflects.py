"""R-21 of spec mcp-aegis-jira-confluence in the shared MCP mock (``tools/mcp_mock/reflects.py``).

A read reflects the writes of ITS platform run (``X-AgentOS-Run``) across the servers of one
process — the mock answers like the system AFTER a grant, so a workflow's read-back is
exercised for real — and a write under a declared ``unreflected_modes`` mode is accepted but
never seen (the "written but not visible" branch). Both are fixture DATA, checked as hard as a
schema (structural half: ``contract.validate_fixture``; cross-fixture half:
``validate_server``). Split from ``test_mcp_mock_contract.py`` (test size budget); reuses its
``mock_pkg`` fixture and ``_hub_view``. The HTTP / one-process routing half is
``test_mcp_mock_multi_server.py``.
"""
from __future__ import annotations

import pytest

from services.tests.test_mcp_mock_contract import _hub_view, mock_pkg  # noqa: F401 - fixture


@pytest.fixture(autouse=True)
def _no_reflected_writes_across_tests():
    """The reflected-write ledger is the PROCESS's (one pod serves the family): start and end
    every test with it empty so no test sees another's run."""
    from tools.mcp_mock import reflects

    reflects._RUN_WRITES.clear()
    yield
    reflects._RUN_WRITES.clear()

# ── R-21: a read reflects the writes of ITS run (across servers); a declared write mode is
#    accepted but never seen ─────────────────────────────────────────────────────────────


def _grant_group(mock_pkg, admin, run_id, username="90002", group="dx-members"):
    return mock_pkg.run_call(admin, "jira-admin", "jira_add_user_to_group",
                             {"group": group, "username": username},
                             idempotency_key=f"{run_id}:grant", run_id=run_id)


def _groups_of(mock_pkg, jira, run_id, username="90002"):
    return mock_pkg.run_call(jira, "jira", "jira_get_user_access", {"username": username},
                             idempotency_key=None, run_id=run_id).output["groups"]


def test_a_read_reflects_a_write_of_the_same_run_across_servers(mock_pkg):
    """``jira_get_user_access`` declares it reflects ``jira-admin.jira_add_user_to_group`` for
    the same username: the group a write of THIS run added is in the next read's answer —
    only for that user, only in that run, only with a run on the call."""
    admin, jira = mock_pkg.MockState("jira-admin"), mock_pkg.MockState("jira")
    assert "dx-members" not in _groups_of(mock_pkg, jira, "run-a")
    _grant_group(mock_pkg, admin, "run-a")
    assert _groups_of(mock_pkg, jira, "run-a")[-1] == "dx-members"
    assert "dx-members" not in _groups_of(mock_pkg, jira, "run-a", username="90001")
    assert "dx-members" not in _groups_of(mock_pkg, jira, "run-b")
    assert "dx-members" not in _groups_of(mock_pkg, jira, None)
    _grant_group(mock_pkg, admin, "run-a")  # replayed by its key: still reflected once
    assert _groups_of(mock_pkg, jira, "run-a").count("dx-members") == 1
    (write,) = admin.stats()["writes"]
    assert write["reflected"] is True
    admin.reset()  # the writing server's reset forgets its reflected writes
    assert "dx-members" not in _groups_of(mock_pkg, jira, "run-a")
    assert mock_pkg.run_writes("run-a") == []


def test_a_template_may_read_a_field_of_an_object_argument_of_the_write(mock_pkg):
    """#2724: ``rsa-by-project.get_customer`` shows the TCQG code a run's ``rsa-vaccine.update_customer`` set —
    the code sits in the write's ``changes`` object (``${changes.tcqg_code}``), a null removes it. Only for
    that customer, only in that run."""
    reader, writer = mock_pkg.MockState("rsa-by-project"), mock_pkg.MockState("rsa-vaccine")

    def tcqg(code, run="run-e"):
        return mock_pkg.run_call(reader, "rsa-by-project", "get_customer", {"customer_code": code},
                                 idempotency_key=None, run_id=run).output["tcqg_code"]

    def update(code, value, key):
        mock_pkg.run_call(writer, "rsa-vaccine", "update_customer",
                          {"customer_code": code, "changes": {"tcqg_code": value}},
                          idempotency_key=key, run_id="run-e")

    base = tcqg("KH-MOCK-0001")
    assert base == "TCQG-MOCK-0001"
    update("KH-MOCK-0001", None, "k1")  # removed from this customer ...
    assert tcqg("KH-MOCK-0001") is None and tcqg("KH-MOCK-0001", run="run-f") == base
    update("KH-MOCK-0099", "TCQG-MOCK-0777", "k2")  # ... assigned to another one
    assert tcqg("KH-MOCK-0099") == "TCQG-MOCK-0777" and tcqg("KH-MOCK-0001") is None


def test_a_write_that_does_not_mention_a_set_field_leaves_it_alone(mock_pkg):
    """#2724: ``update_customer`` with ``changes`` that has no ``tcqg_code`` (here a status change) must not
    raise and must not change what the read shows; a present null still applies (see the test above)."""
    reader, writer = mock_pkg.MockState("rsa-by-project"), mock_pkg.MockState("rsa-vaccine")

    def tcqg():
        return mock_pkg.run_call(reader, "rsa-by-project", "get_customer", {"customer_code": "KH-MOCK-0001"},
                                 idempotency_key=None, run_id="run-g").output["tcqg_code"]

    base = tcqg()
    mock_pkg.run_call(writer, "rsa-vaccine", "update_customer",
                      {"customer_code": "KH-MOCK-0001", "changes": {"status": "inactive"}},
                      idempotency_key="k1", run_id="run-g")
    assert tcqg() == base
    mock_pkg.run_call(writer, "rsa-vaccine", "update_customer",
                      {"customer_code": "KH-MOCK-0001", "changes": {"tcqg_code": None}},
                      idempotency_key="k2", run_id="run-g")
    assert tcqg() is None  # a present null still applies


def test_a_reflected_write_shows_through_a_read_mode_and_a_bare_array_answer(mock_pkg):
    """The reflection sits ON TOP of the base answer: a mode that answers "no group" still
    shows the group this run added (an existing account with none, then granted); the
    aegis bare-array answer of Confluence gains the group as a list item the hub reads as
    ``items``; the role read lists the granted user as an actor matched on BOTH arguments."""
    conf_admin, conf = mock_pkg.MockState("confluence-admin"), mock_pkg.MockState("confluence")
    conf.set_mode("confluence.confluence_get_user_groups", "no_groups")
    mock_pkg.run_call(conf_admin, "confluence-admin", "confluence_add_user_to_group",
                      {"group": "nhom-mau-xem", "username": "90003"},
                      idempotency_key="k1", run_id="run-c")
    out = mock_pkg.run_call(conf, "confluence", "confluence_get_user_groups",
                            {"username": "90003"}, idempotency_key=None, run_id="run-c").output
    assert out == ["nhom-mau-xem"]
    schema = next(t for t in mock_pkg.load_fixture("confluence")["tools"]
                  if t["name"] == "confluence_get_user_groups")["output_schema"]
    assert _hub_view(out, schema)["items"] == ["nhom-mau-xem"]
    admin, jira = mock_pkg.MockState("jira-admin"), mock_pkg.MockState("jira")
    mock_pkg.run_call(admin, "jira-admin", "jira_add_user_to_project_role",
                      {"project_key": "TADS", "role_id": "10001", "username": "90001"},
                      idempotency_key="k2", run_id="run-c")
    def actors(role_id):
        return [a["name"] for a in mock_pkg.run_call(
            jira, "jira", "jira_get_project_role", {"project_key": "TADS", "role_id": role_id},
            idempotency_key=None, run_id="run-c").output["actors"]]
    assert actors("10001")[-1] == "90001" and "90001" not in actors("10002")


def test_a_write_under_a_declared_unreflected_mode_is_accepted_but_never_seen(mock_pkg):
    """The "written but not visible" branch (spec mcp-aegis-jira-confluence R-21): the mode
    ``not_reflected`` answers, counts and ledgers the write with an audit_ref exactly like
    the default — only the later read of the same run does not show it."""
    admin, jira = mock_pkg.MockState("jira-admin"), mock_pkg.MockState("jira")
    admin.set_mode("jira-admin.jira_add_user_to_group", "not_reflected")
    out = _grant_group(mock_pkg, admin, "run-d")
    assert out.output == mock_pkg.resolve_output("jira-admin", "jira_add_user_to_group",
                                                  {"group": "dx-members", "username": "90002"})
    assert out.audit_ref and admin.stats()["calls"] == {"jira-admin.jira_add_user_to_group": 1}
    (write,) = admin.stats()["writes"]
    assert write["reflected"] is False and write["arguments"]["group"] == "dx-members"
    assert "dx-members" not in _groups_of(mock_pkg, jira, "run-d")
    assert mock_pkg.run_writes("run-d") == []


@pytest.mark.parametrize(("patch", "match"), [
    ({"reflects": [{"write": "jira-admin.jira_add_user_to_group", "match": {"username": "username"},
                    "append": {"name": "${group}"}}]}, "not list fields"),
    ({"reflects": [{"write": "jira-admin.jira_add_user_to_group", "match": {"nope": "username"},
                    "append": {"groups": "${group}"}}]}, "not inputs"),
    ({"reflects": [{"write": "jira-admin.jira_add_user_to_group", "match": {"username": "username"}}]},
     "keys must be"),
    ({"reflects": [{"write": "nope", "match": {"username": "username"},
                    "append": {"groups": "${group}"}}]}, "<server>.<tool>"),
    ({"effects": "write", "idempotency": "run_step",
      "reflects": [{"write": "jira-admin.jira_add_user_to_group", "match": {"username": "username"},
                    "append": {"groups": "${group}"}}]}, "only a read tool"),
    ({"unreflected_modes": ["default"]}, "only a write tool"),
])
def test_a_reflects_declaration_is_checked_as_hard_as_a_schema(mock_pkg, patch, match):
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    fixture = mock_pkg.load_fixture("jira")
    tool = next(t for t in fixture["tools"] if t["name"] == "jira_get_user_access")
    tool.update(patch)
    with pytest.raises(FixtureContractError, match=match):
        validate_fixture(fixture, expected_key="jira")


def test_a_reflects_target_must_be_a_served_write_with_those_arguments(mock_pkg, monkeypatch):
    """The cross-fixture half (``validate_server``): the write exists, is a write, and every
    ``match`` value / ``${…}`` of the template is one of its arguments."""
    real = mock_pkg.load_fixture

    def patched(key):
        data = real(key)
        if key == "jira":
            tool = next(t for t in data["tools"] if t["name"] == "jira_get_user_access")
            tool["reflects"] = [{"write": "jira-admin.jira_add_user_to_group",
                                 "match": {"username": "username"},
                                 "append": {"groups": "${group_name}"}}]
        return data
    monkeypatch.setattr(mock_pkg, "load_fixture", patched)
    with pytest.raises(mock_pkg.MockFixtureError, match="group_name"):
        mock_pkg.validate_server("jira")
    for key in mock_pkg.server_keys():  # the shipped fixtures all pass both halves
        monkeypatch.setattr(mock_pkg, "load_fixture", real)
        mock_pkg.validate_server(key)
