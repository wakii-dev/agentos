"""Spec kb-doc-faq-lifecycle v2 R-40 / D-18 (T-15): the golden runner refuses to run while
a tenant's KB chatbot is paused, and says why. No network: the notice door is faked at
the ``http.get`` seam the pre-flight uses; ``main`` is exercised with ``execute`` doubled."""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.ai.eval import kb_golden_run as runner
from services.runtime.ai.eval import kb_golden_switch as preflight


class _Resp:
    def __init__(self, status: int, body: dict) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> dict:
        return self._body


class _Http:
    def __init__(self, by_user: dict[str, _Resp]) -> None:
        self.by_user = by_user
        self.seen: list[tuple[str, str]] = []

    async def get(self, url: str, headers: dict) -> _Resp:
        user = headers["Authorization"].removeprefix("Bearer tok-")
        self.seen.append((url, user))
        return self.by_user[user]


async def _token(user: str) -> str:
    return f"tok-{user}"


def _check(http: _Http, users: dict[str, str]) -> None:
    asyncio.run(preflight.assert_answering(http, "https://h/api/", users, _token))


def test_every_tenant_on_passes_and_asks_the_notice_door_as_the_asking_account():
    http = _Http({"a": _Resp(200, {"state": "on"}), "b": _Resp(200, {"state": "on"})})
    _check(http, {"fptshop": "a", "long_chau": "b"})
    assert http.seen == [("https://h/api/kb/chat-switch/notice", "a"),
                         ("https://h/api/kb/chat-switch/notice", "b")]


@pytest.mark.parametrize("resp,needle", [
    (_Resp(200, {"state": "off"}), "is paused"),
    (_Resp(200, {}), "state=unknown"),
    (_Resp(403, {}), "HTTP 403"),
])
def test_a_paused_or_unreadable_switch_stops_the_run(resp, needle):
    with pytest.raises(preflight.ChatbotPaused, match=needle):
        _check(_Http({"a": resp}), {"fptshop": "a"})


def test_the_cli_exits_2_with_the_reason_before_any_turn(tmp_path, monkeypatch, capsys):
    seen: dict = {}

    async def fake_execute(conversations, **kw):
        seen.update(kw)
        raise preflight.ChatbotPaused("the KB chatbot of tenant 'fptshop' is paused")

    monkeypatch.setattr(runner, "execute", fake_execute)
    golden = tmp_path / "conversations.jsonl"
    golden.write_text('{"id": "c1", "kind": "direct", "tenant": "fptshop", '
                      '"turns": [{"user": "q"}]}\n', encoding="utf-8")
    code = runner.main(["--golden", str(golden), "--out", str(tmp_path / "run"),
                        "--password", "x"])
    assert code == 2 and seen["preflight"] is True
    assert "is paused" in capsys.readouterr().err
    assert not (tmp_path / "run" / "run.json").exists()
