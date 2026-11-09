"""R-17 (spec ams-w1-auto-access-monitor, #1946): a ``suggested_from`` with ``each`` lists
entries, then reads ONE call per kept entry and unions the answers — re-computed on the
card's current edits; any failure falls back to the static ``suggested`` with a reason."""
from __future__ import annotations

import asyncio

from services.api import _approval_options as ao
from services.api import _approval_suggest_fanout as fo
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_options import Choice

ROLES = [("Administrators", ".../role/10002"), ("Developers", ".../role/10001"),
         ("Project Developers", ".../role/10200")]
GROUPS = {"10001": ["g-dev", "g-shared"], "10200": ["g-shared", "g-pd"],
          "10002": ["jira-administrators"]}


def _entry(**each) -> dict:
    return {"suggested": "${s1.groups}", "suggested_from": {
        "server": "jira", "tool": "list_roles", "items": "/items", "value": "value",
        "label": "key", "arguments": {"project_key": "${project}"},
        "each": {"as": "role", "exclude": ["Administrators"],
                 "derive": {"id": "regex_extract(col['value'], '[0-9]+$')"},
                 "tool": "role_groups", "items": "/actors", "value": "group",
                 "label": "group", "keep_items": {"field": "actors"},
                 "arguments": {"project_key": "${project}", "role_id": "${role.id}"},
                 **each}}}


def _patch_board(monkeypatch) -> None:
    monkeypatch.setattr(ao, "_board", lambda store, run, definition, edits=None: {
        "project": "OLD", "s1": {"groups": ["static"]}, **dict(edits or {})})


def _loader(calls: list, fail_role: str | None = None):
    async def load(raw, bound):
        calls.append((raw["tool"], dict(bound), raw.get("keep_items")))
        if raw["tool"] == "list_roles":
            return [Choice(v, k) for k, v in ROLES]
        if bound["role_id"] == fail_role:
            raise McpCallError("boom")
        return [Choice(g, g) for g in GROUPS[bound["role_id"]]]
    return load


def _run(entry, load, edits=None):
    return asyncio.run(ao._suggested(None, entry, {}, {}, edits or {}, query="", load=load))


def test_edited_project_fans_out_over_roles_unioned(monkeypatch) -> None:
    _patch_board(monkeypatch)
    calls: list = []
    pairs, reason = _run(_entry(), _loader(calls), {"project": "TADS"})
    assert reason is None
    assert [c.value for c in pairs] == ["g-dev", "g-shared", "g-pd"]  # deduped, ordered
    assert calls[0][:2] == ("list_roles", {"project_key": "TADS"})
    assert [c[1] for c in calls[1:]] == [{"project_key": "TADS", "role_id": "10001"},
                                         {"project_key": "TADS", "role_id": "10200"}]
    assert all(c[2] == {"field": "actors"} for c in calls[1:])  # keep_items forwarded


def test_cap_exceeded_falls_back_with_reason(monkeypatch) -> None:
    _patch_board(monkeypatch)
    calls: list = []
    pairs, reason = _run(_entry(max=1), _loader(calls))
    assert [c.value for c in pairs] == ["static"] and "giới hạn 1" in reason
    assert len(calls) == 1  # no role read past the cap


def test_sub_call_error_falls_back_never_partial(monkeypatch) -> None:
    _patch_board(monkeypatch)
    pairs, reason = _run(_entry(), _loader([], fail_role="10200"))
    assert [c.value for c in pairs] == ["static"] and "boom" in reason


def test_bad_declaration_fails_loud(monkeypatch) -> None:
    _patch_board(monkeypatch)
    pairs, reason = _run(_entry(max=0), _loader([]))
    assert [c.value for c in pairs] == ["static"] and "max" in reason


def test_without_each_single_call_unchanged(monkeypatch) -> None:
    _patch_board(monkeypatch)
    entry = _entry()
    entry["suggested_from"].pop("each")
    calls: list = []
    pairs, _ = _run(entry, _loader(calls))
    assert len(calls) == 1 and [c.label for c in pairs] == [k for k, _ in ROLES]


def test_timeout_is_bounded(monkeypatch) -> None:
    _patch_board(monkeypatch)
    monkeypatch.setattr(fo, "FANOUT_TIMEOUT_S", 0.01)

    async def slow(raw, bound):
        await asyncio.sleep(1)
        return []
    pairs, reason = _run(_entry(), slow)
    assert [c.value for c in pairs] == ["static"] and "giây" in reason
