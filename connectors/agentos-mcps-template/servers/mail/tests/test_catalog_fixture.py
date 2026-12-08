"""Contract pins (spec mail-worker R-2, R-3, AD-6): each route's catalog holds exactly its
one tool, and that tool's definition equals, byte for byte, the tool of the same name in
the platform mock fixture (mail.json keeps older tools for other packs, so the files are
compared tool by tool, not whole). The fixtures live in the agentos repo; once this
template is its own repo (agentos-mcps) the comparison is skipped."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import server as mail

AGENTOS = Path(__file__).resolve().parents[5]
FIXTURES = AGENTOS / "tools" / "mcp_mock" / "fixtures"
IN_AGENTOS = (AGENTOS / "services").is_dir()
ROUTES = {"send": ("mail.json", "mail", "send_tracked_mail"),
          "dispatch": ("mail-dispatch.json", "mail-dispatch", "get_mail_dispatch"),
          "replies": ("mail-replies.json", "mail-replies", "list_mail_replies")}


def _raw(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _canon(tool: dict) -> bytes:
    return json.dumps(tool, ensure_ascii=False, sort_keys=True).encode("utf-8")


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_each_route_has_its_one_tool_and_server_key(route):
    fixture, server_key, tool = ROUTES[route]
    raw = _raw(mail.CATALOGS[route])
    assert raw["server_key"] == server_key
    assert [t["name"] for t in raw["tools"]] == [tool]
    assert mail.load_catalog(mail.CATALOGS[route]).server_key == server_key


@pytest.mark.skipif(not IN_AGENTOS, reason="not inside the agentos repo")
@pytest.mark.parametrize("route", sorted(ROUTES))
def test_tool_definition_is_byte_equal_to_the_fixture(route):
    fixture, server_key, tool = ROUTES[route]
    fx = _raw(FIXTURES / fixture)
    assert fx["server_key"] == server_key
    (theirs,) = [t for t in fx["tools"] if t["name"] == tool]
    (ours,) = _raw(mail.CATALOGS[route])["tools"]
    assert _canon(ours) == _canon(theirs)
