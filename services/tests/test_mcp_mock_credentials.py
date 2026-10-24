"""The mock ENFORCES a ``skill_owner_secret`` server's declared credential header.

Before E2E-2 the mock only asserted a bearer, so a gateway that dropped the owner's PAT
header (``X-Jira-Token``) still answered every call — the factory lane passed with the
runtime service token alone and the passthrough was unproven (E2E-1 debt P2). Now a
fixture may declare ``credential_headers`` (server level, same names the platform
registers as ``mcp_servers.credential_headers``) and both mock transports refuse a
``tools/call`` that carries none of them, before any canned answer or counter.

Imports only the PURE half (``tools.mcp_mock``) — the SDK is not in this venv; the
server calls the same ``credential_refusal`` (the kind lane proves the wiring).
"""
from __future__ import annotations

import copy

import pytest


@pytest.fixture(scope="module")
def mock_pkg():
    import tools.mcp_mock as pkg

    return pkg


def test_jira_declares_the_owner_pat_headers(mock_pkg):
    from tools.mcp_mock.contract import credential_headers

    assert credential_headers(mock_pkg.load_fixture("jira-confluence")) == (
        "X-Jira-Token", "X-Confluence-Token")


@pytest.mark.parametrize("headers", [
    None, {}, {"x-jira-token": ""}, {"x-jira-token": "   "},
    {"x-jira-token": "a b"}, {"authorization": "Bearer svc"},
])
def test_a_call_without_the_owner_header_is_refused(mock_pkg, headers):
    refusal = mock_pkg.credential_refusal("jira-confluence", headers)
    assert refusal and "X-Jira-Token" in refusal


@pytest.mark.parametrize("name", ["x-jira-token", "x-confluence-token"])
def test_any_declared_header_lets_the_call_through(mock_pkg, name):
    assert mock_pkg.credential_refusal("jira-confluence", {name: "pat-123"}) is None


def test_starlette_style_case_insensitive_headers_are_read_lowercase(mock_pkg):
    class Headers(dict):  # Starlette Headers: lower-case keys, case-insensitive get
        def get(self, key, default=None):
            return super().get(key.lower(), default)

    assert mock_pkg.credential_refusal(
        "jira-confluence", Headers({"x-jira-token": "pat"})) is None


def test_a_server_that_declares_nothing_never_refuses(mock_pkg):
    # user-token systems (inside/ssc) authenticate by the bearer only
    assert mock_pkg.credential_refusal("inside", None) is None


@pytest.mark.parametrize("bad", [[], "X-Jira-Token", ["bad header"], ["Authorization"]])
def test_a_malformed_declaration_is_a_contract_break(mock_pkg, bad):
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    data = copy.deepcopy(mock_pkg.load_fixture("jira-confluence"))
    data["credential_headers"] = bad
    with pytest.raises(FixtureContractError, match="credential_headers"):
        validate_fixture(data)
