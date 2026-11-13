"""#1711 — the "sign in with a company account" sentence names the system, never its key.

The run form's choices door reaches the hub (``mcp_client_hub._resolve_token``), which
knew only ``policy.server_key`` and put it in the sentence ("lc-leave chỉ nhận yêu cầu
…"). The run door read ``COALESCE(display_name, server_key)``, so a server without a
display name leaked its key there too. Both now go through the display name only
(``server_display_names`` / ``_COMPANY_SERVERS_SQL``); no name ⇒ "Hệ thống công ty".

Offline (no PG): a scripted connection stands in for ``mcp_servers``. The hub test is red
when ``server_display_names`` is dropped from the hub again.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from dataclasses import dataclass

import pytest

from services.runtime.tools import mcp_client_hub, mcp_requester_identity as rid

_PASSWORD_BEARER = "opaque-usertok"  # not a JWT ⇒ no company identity


class _Cursor:
    def __init__(self, rows: list[dict], seen: list) -> None:
        self._rows, self._seen = rows, seen

    def execute(self, sql: str, params: tuple) -> None:
        self._seen.append((sql, params))

    def fetchall(self) -> list[dict]:
        keys = self._seen[-1][1][1]
        return [r for r in self._rows if r["server_key"] in keys]


class _Conn:
    """``mcp_servers`` rows of one tenant; records every query."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows, self.seen = rows, []

    @contextmanager
    def cursor(self, **_kw):
        yield _Cursor(self.rows, self.seen)


def test_display_names_follow_the_asked_order_and_drop_missing_ones() -> None:
    conn = _Conn([{"server_key": "lc-leave", "name": "Inside — xem nghỉ phép"},
                  {"server_key": "no-name", "name": None}])
    got = rid.server_display_names(conn, tenant_id="long_chau",
                                   server_keys=["no-name", "lc-leave", "absent"])
    assert got == ["Inside — xem nghỉ phép"]
    assert conn.seen[0][1] == ("long_chau", ["no-name", "lc-leave", "absent"])


def test_no_connection_reads_nothing() -> None:
    assert rid.server_display_names(None, tenant_id="t", server_keys=["lc-leave"]) == []


def test_run_door_sql_never_falls_back_to_the_machine_key() -> None:
    assert "s.server_key) AS name" not in rid._COMPANY_SERVERS_SQL
    assert "NULLIF(s.display_name, '') AS name" in rid._COMPANY_SERVERS_SQL


def test_sentence_without_a_name_says_company_system() -> None:
    text = rid.sso_required_message(None, [])
    assert text.startswith("Hệ thống công ty chỉ nhận yêu cầu từ tài khoản công ty")


@dataclass(frozen=True)
class _Policy:
    tenant_id: str = "long_chau"
    server_key: str = "lc-leave"
    tool_name: str = "getLeaveTypes"
    token_strategy: str = "user"
    transport: str = "aegis"
    zone: str = "internal"


@pytest.mark.parametrize("rows, shown", [
    ([{"server_key": "lc-leave", "name": "Inside — xem nghỉ phép"}], "Inside — xem nghỉ phép"),
    ([{"server_key": "lc-leave", "name": None}], "Hệ thống công ty"),
], ids=["named", "unnamed"])
def test_hub_sso_refusal_names_the_system_not_its_key(monkeypatch, rows, shown) -> None:
    monkeypatch.setattr(rid, "_provider_labels", lambda _t: ["FPTShop", "Long Châu"])
    conn = _Conn(rows)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        asyncio.run(mcp_client_hub._resolve_token(
            _Policy(), principal_token=_PASSWORD_BEARER, vault=None, worker_id=None,
            conn=conn))
    assert err.value.reason == rid.REASON_SSO_REQUIRED
    text = str(err.value)
    assert text.startswith(f"{shown} chỉ nhận yêu cầu")
    assert "lc-leave" not in text
    assert "«FPTShop» hoặc «Long Châu»" in text
