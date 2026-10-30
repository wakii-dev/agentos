"""Fixture ``verified_against`` (spec wf-readiness R-5, T-1): the date a mock tool's shape was
last checked against the REAL upstream — ``YYYY-MM-DD`` or ``null``; absent = never verified.

Lives beside ``test_mcp_mock_contract.py`` (which holds the refusal cases in its generic
contract-break table) because that file sits at its 800-LOC budget. Same import rule: only
the PURE half of the mock (``tools.mcp_mock.contract``), never the server.
"""
from __future__ import annotations

import pytest

from tools.mcp_mock.contract import (
    VERIFIED_AGAINST_KEY,
    FixtureContractError,
    check_verified_against,
    tool_verified_against,
    validate_fixture,
)


@pytest.fixture
def fixture():
    from tools.mcp_mock import load_fixture

    return load_fixture("dsms")


@pytest.mark.parametrize("value", ["2026-10-30", None])
def test_a_date_or_null_is_accepted_and_read_back(fixture, value):
    tool = fixture["tools"][0]
    tool[VERIFIED_AGAINST_KEY] = value
    validate_fixture(fixture)
    assert tool_verified_against(tool) == value


def test_an_absent_key_reads_as_none(fixture):
    tool = fixture["tools"][0]
    assert VERIFIED_AGAINST_KEY not in tool
    validate_fixture(fixture)
    assert tool_verified_against(tool) is None


@pytest.mark.parametrize("value", ["30/10/2026", "2026-10", "2026-13-45", 20261030, True, ""])
def test_anything_else_is_refused_with_the_key_named(fixture, value):
    tool = fixture["tools"][0]
    tool[VERIFIED_AGAINST_KEY] = value
    with pytest.raises(FixtureContractError, match=VERIFIED_AGAINST_KEY):
        validate_fixture(fixture)
    with pytest.raises(FixtureContractError, match=VERIFIED_AGAINST_KEY):
        tool_verified_against(tool)


def test_shipped_fixtures_carry_no_unverified_value():
    """Every shipped fixture passes the rule as it ships (absent or a real date)."""
    from tools.mcp_mock import FIXTURE_DIR, load_fixture

    for path in sorted(FIXTURE_DIR.glob("*.json")):
        for tool in load_fixture(path.stem)["tools"]:
            check_verified_against(tool, f"{path.stem}.{tool['name']}")
