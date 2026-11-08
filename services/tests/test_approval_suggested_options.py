"""R-11 (spec ams-w1-auto-access-monitor): the run's suggestions are the card picker's
first options, and a ``suggested_from`` source re-reads them on the card's CURRENT edits."""
from __future__ import annotations

import asyncio

import pytest

from services.api import _approval_options as ao
from services.runtime.tools.mcp_options import Choice, OptionsSourceError


def _patch_board(monkeypatch, base: dict) -> None:
    monkeypatch.setattr(ao, "_board", lambda store, run, definition, edits=None: {
        **base, **dict(edits or {})})


def test_merge_lists_suggestions_first_and_marked() -> None:
    merged = ao.merge_suggested([Choice("g1", "g1")], [Choice("g2", "g2"), Choice("g1", "G1")])
    assert [(c.value, mark) for c, mark in merged] == [("g1", True), ("g2", False)]


def test_static_suggested_ref_read_on_blackboard(monkeypatch) -> None:
    _patch_board(monkeypatch, {"s1": {"groups": ["a", "b", "a"]}})
    pairs, reason = asyncio.run(ao._suggested(
        None, {"suggested": "${s1.groups}"}, {}, {}, {}, query="", load=None))
    assert [c.value for c in pairs] == ["a", "b"] and reason is None


def test_suggested_from_uses_current_edit(monkeypatch) -> None:
    _patch_board(monkeypatch, {"project": "OLD"})
    seen: list[dict] = []

    async def load(raw, bound):
        seen.append(bound)
        return [Choice(f"{bound['key']}-grp", f"{bound['key']}-grp")]

    entry = {"suggested_from": {"server": "s", "tool": "t", "items": "/items",
                                "value": "name", "arguments": {"key": "${project}"}}}
    pairs, _ = asyncio.run(ao._suggested(
        None, entry, {}, {}, {"project": "NEW"}, query="", load=load))
    assert seen == [{"key": "NEW"}] and [c.value for c in pairs] == ["NEW-grp"]


def test_suggested_from_failure_falls_back_to_static_with_reason(monkeypatch) -> None:
    _patch_board(monkeypatch, {"project": "P", "s1": {"groups": ["x"]}})

    async def load(raw, bound):
        raise OptionsSourceError("boom")

    entry = {"suggested": "${s1.groups}", "suggested_from": {
        "server": "s", "tool": "t", "items": "/items", "value": "name",
        "arguments": {"key": "${project}"}}}
    pairs, reason = asyncio.run(ao._suggested(None, entry, {}, {}, {}, query="", load=load))
    assert [c.value for c in pairs] == ["x"] and reason and "boom" in reason


@pytest.mark.parametrize("query,expected", [("b", ["b"]), ("", ["a", "b"])])
def test_suggestions_filtered_by_query(monkeypatch, query, expected) -> None:
    _patch_board(monkeypatch, {"s1": {"groups": ["a", "b"]}})
    pairs, _ = asyncio.run(ao._suggested(
        None, {"suggested": "${s1.groups}"}, {}, {}, {}, query=query, load=None))
    assert [c.value for c in pairs] == expected
