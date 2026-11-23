"""HR-07b T-18 / R-3 (2026-11-23) — server-side token renewal through ``Set-Cookie``.

A gateway portal (eContract: JHipster gateway + UAA) renews an expired token when the
request carries a live refresh cookie and answers it in ``Set-Cookie``. Same offline
harness as ``test_portal_session_api``; every value below is synthetic.
"""
from __future__ import annotations

import time

import httpx
import pytest

from services.runtime.activities import portal_session_api as psa
from services.runtime.activities.portal_session_helpers import merge_set_cookies
from services.runtime.operations.base import AwaitingLoginError
from services.tests.test_portal_session_api import (  # noqa: F401 - _pin_dns is autouse
    EXPIRED, FRESH, FRESH2, HOST, FakeRefresh, FakeSessionApi, Portal, _jwt, _json, _metric,
    _payload, _pin_dns, _run,
)

NOW = 1_800_000_000.0


def _jar(*cookies: dict) -> dict:
    return {"cookies": [dict(c) for c in cookies], "origins": []}


def _ok(rows: list[dict], *set_cookies: str) -> httpx.Response:
    return httpx.Response(200, json={"content": rows},
                          headers=[("set-cookie", c) for c in set_cookies])


# ── merge_set_cookies (pure) ─────────────────────────────────────────────────


def test_merge_replaces_same_cookie_and_adds_new():
    state = _jar({"name": "access_token", "value": "old", "domain": HOST, "path": "/"})
    changed = merge_set_cookies(state, [
        "access_token=new; Path=/; HttpOnly; Secure; SameSite=Strict",
        "refresh_token=r2; Path=/; Max-Age=604800"], host=HOST, now=NOW)
    assert changed
    by = {c["name"]: c for c in state["cookies"]}
    assert by["access_token"]["value"] == "new" and by["access_token"]["httpOnly"]
    assert by["access_token"]["sameSite"] == "Strict" and by["access_token"]["expires"] == -1
    assert by["refresh_token"]["expires"] == NOW + 604800
    assert by["refresh_token"]["domain"] == HOST and by["refresh_token"]["sameSite"] == "Lax"


def test_merge_same_value_is_no_change():
    state = _jar({"name": "access_token", "value": "v", "domain": HOST, "path": "/"})
    assert not merge_set_cookies(state, ["access_token=v; Path=/"], host=HOST, now=NOW)


@pytest.mark.parametrize("line", [
    "SID=x; Max-Age=0", "SID=x; Expires=Thu, 01 Jan 1970 00:00:00 GMT"])
def test_merge_deletes_expired_cookie(line):
    state = _jar({"name": "SID", "value": "x", "domain": f".{HOST}", "path": "/"})
    assert merge_set_cookies(state, [line + f"; Domain={HOST}"], host=HOST, now=NOW)
    assert state["cookies"] == []


def test_merge_ignores_other_domains_and_keeps_parent_domain():
    state = _jar()
    assert not merge_set_cookies(state, ["t=1; Domain=evil.example.org",
                                         "t=1; Domain=com"], host=HOST, now=NOW)
    assert merge_set_cookies(state, ["p=1; Domain=example.test"], host=HOST, now=NOW)
    assert state["cookies"][0]["domain"] == ".example.test"


def test_merge_skips_unparseable_lines():
    state = _jar()
    assert not merge_set_cookies(state, ["\x00bad", ""], host=HOST, now=NOW)


# ── the read ────────────────────────────────────────────────────────────────


def test_expired_token_renewed_by_server_set_cookie_no_browser():
    portal = Portal([_ok([{"i": 1}, {"i": 2}], f"access_token={FRESH2}; Path=/; HttpOnly"),
                     _ok([{"i": 3}])])
    api, refresh = FakeSessionApi([_payload(EXPIRED, 7)]), FakeRefresh(None)
    before = _metric("econtract", "refreshed")
    out = _run(portal, api, refresh)
    assert [r["i"] for r in out["records"]] == [1, 2, 3]
    assert refresh.calls == []
    (write,) = api.writes
    assert write["expected_generation"] == 7
    tokens = [c["value"] for c in write["storage_state"]["cookies"]
              if c["name"] == "access_token"]
    assert tokens == [FRESH2]  # the stale copy is replaced, other-domain cookies dropped
    assert f"access_token={EXPIRED}" in portal.requests[0].headers["cookie"]
    assert f"access_token={FRESH2}" in portal.requests[1].headers["cookie"]
    assert _metric("econtract", "refreshed") == before + 1


def test_every_change_is_written_with_the_new_generation():
    third = _jwt(9000, jti="third")
    portal = Portal([_ok([{"i": 1}, {"i": 2}], f"access_token={FRESH2}; Path=/"),
                     _ok([{"i": 3}], f"access_token={third}; Path=/")])
    api = FakeSessionApi([_payload(EXPIRED, 7)])
    _run(portal, api)
    assert [w["expected_generation"] for w in api.writes] == [7, 8]


def test_unchanged_set_cookie_writes_nothing():
    portal = Portal([_ok([{"i": 1}], f"access_token={FRESH}; Path=/")])
    api = FakeSessionApi([_payload(FRESH)])
    before = _metric("econtract", "ok")
    _run(portal, api)
    assert api.writes == [] and _metric("econtract", "ok") == before + 1


def test_token_near_expiry_is_sent_without_browser():
    soon = _jwt(100)  # valid, but inside the 5-minute margin the old R-3 refreshed on
    portal, refresh = Portal([_json([{"i": 1}])]), FakeRefresh(None)
    assert _run(portal, FakeSessionApi([_payload(soon)]), refresh) == {"records": [{"i": 1}]}
    assert refresh.calls == [] and f"access_token={soon}" in portal.requests[0].headers["cookie"]


def test_logged_out_answer_set_cookie_is_not_stored():
    wipe = httpx.Response(401, headers=[("set-cookie", "access_token=; Max-Age=0; Path=/")])
    api = FakeSessionApi([_payload(EXPIRED)])
    with pytest.raises(AwaitingLoginError):
        _run(Portal([wipe]), api, FakeRefresh(None))
    assert api.writes == []


def test_set_cookie_for_another_domain_is_not_written():
    portal = Portal([_ok([{"i": 1}], "access_token=x; Domain=evil.example.org; Path=/")])
    api = FakeSessionApi([_payload(FRESH)])
    _run(portal, api)
    assert api.writes == []


def test_write_error_on_harvest_fails_loud():
    from services.runtime.runtime_session_client import RuntimeSessionError

    api = FakeSessionApi([_payload(EXPIRED)],
                         write_exc=RuntimeSessionError(403, "SESSION_NOT_OWNER"))
    with pytest.raises(psa.PortalSessionError, match="403 SESSION_NOT_OWNER"):
        _run(Portal([_ok([{"i": 1}], f"access_token={FRESH2}; Path=/")]), api)


def test_session_expiry_check_is_wall_clock_free():
    """The merge reads ``now`` from the caller: a past Expires is relative to it."""
    future = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(NOW + 3600))
    state = _jar()
    assert merge_set_cookies(state, [f"a=1; Expires={future}"], host=HOST, now=NOW)
    assert state["cookies"][0]["expires"] == NOW + 3600
