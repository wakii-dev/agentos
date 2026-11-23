"""HR-07b T-3 / G-1 — live capability ``portal_session_api`` (R-1, R-2, R-3, R-17).

Offline: the HTTP side runs through the REAL ``tools/http_gateway.fetch`` on an
``httpx.MockTransport`` (only the DNS pin is faked), the session API / browser refresh
are injected seams. Every value below is synthetic.
"""
from __future__ import annotations

import asyncio
import base64
import functools
import json
import logging
import time
from typing import Any

import httpx
import pytest

from services.runtime.activities import portal_session_api as psa
from services.runtime.activities import portal_session_refresh as psr
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.runtime_session_client import RuntimeSessionError
from services.runtime.specs.live_capabilities import (
    FetchConfigError, live_capability, validate_live_config,
)

HOST = "econtract.example.test"
LOGIN_URL = f"https://{HOST}/app/login"
PORTAL = {"source_system": "econtract", "display_name": "eContract", "login_url": LOGIN_URL}
EMAIL = "x@example.com"
COOKIE_VALUE = "SIDVALUE-0123456789abcdef"


def _jwt(exp_in: float, **claims: Any) -> str:
    def seg(obj: dict) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")
    body = {"exp": int(time.time() + exp_in), "ui": {"login": EMAIL, "orgIn": ["ORG1"]},
            **claims}
    return f"{seg({'alg': 'RS256', 'typ': 'JWT'})}.{seg(body)}.c2lnbmF0dXJl"


FRESH = _jwt(3600)
FRESH2 = _jwt(7200, jti="second")
EXPIRED = _jwt(-60)


def _state(token: str) -> dict:
    return {"cookies": [
        {"name": "access_token", "value": token, "domain": HOST, "path": "/"},
        {"name": "SID", "value": COOKIE_VALUE, "domain": f".{HOST}", "path": "/"},
        {"name": "access_token", "value": _jwt(99999), "domain": "other.example.org"},
        {"name": "tracker", "value": "LEAKME-other-domain", "domain": "ads.example.org"},
    ], "origins": []}


def _payload(token: str, generation: int = 7) -> dict:
    return {"storage_state": _state(token), "session": {}, "credential_generation": generation}


def _params(**over: Any) -> dict:
    base = {
        "portal": "econtract", "token_cookie": "access_token",
        "refresh_url": f"https://{HOST}/app/",
        "path": "/app/services/envelope/api/envelope/status/processing",
        "query": {"sort": "createdDate,desc",
                  "search": {"owner": "{{session.claim.ui.login}}",
                             "orgIn": "{{session.claim.ui.orgIn}}"}},
        "rows_path": "content", "page_size": 2, "max_pages": 5, "max_rows": 100,
    }
    base.update(over)
    return base


class FakeStore:
    def __init__(self) -> None:
        self.audits: list[dict] = []

    def audit(self, **event: Any) -> None:
        self.audits.append(event)


class FakeSessionApi:
    """The runtime session seam: portal catalog, own-key pick, read, write."""

    def __init__(self, reads: list[dict], *, key: str | None = "sess:econtract:hr",
                 write_exc: Exception | None = None,
                 read_exc: Exception | None = None) -> None:
        self._reads, self.key, self.write_exc = reads, key, write_exc
        self.read_exc = read_exc
        self.read_calls: list[dict] = []
        self.writes: list[dict] = []
        self.key_calls: list[dict] = []

    def portal(self, slug: str, *, tenant_id: str) -> dict | None:
        assert tenant_id == "t1"
        return dict(PORTAL) if slug == "econtract" else None

    def session_key(self, store: Any, *, tenant_id: str, owner: str | None,
                    source_system: str) -> str | None:
        self.key_calls.append({"tenant_id": tenant_id, "owner": owner,
                               "source_system": source_system})
        return self.key

    def read(self, key: str, *, chain: str | None, on_behalf_of: str | None) -> dict:
        self.read_calls.append({"key": key, "chain": chain, "on_behalf_of": on_behalf_of})
        if self.read_exc is not None:
            raise self.read_exc
        return self._reads[min(len(self.read_calls), len(self._reads)) - 1]

    def write(self, key: str, *, chain: str | None, on_behalf_of: str | None,
              expected_generation: int, storage_state: dict) -> dict:
        self.writes.append({"key": key, "expected_generation": expected_generation,
                            "storage_state": storage_state, "on_behalf_of": on_behalf_of})
        if self.write_exc is not None:
            raise self.write_exc
        return {"ok": True, "credential_generation": expected_generation + 1}


class FakeRefresh:
    def __init__(self, result: dict | None) -> None:
        self.result, self.calls = result, []

    async def __call__(self, storage_state: dict, **kw: Any) -> dict | None:
        self.calls.append(kw)
        return self.result


class Portal:
    """MockTransport handler: scripted responses, records every request."""

    def __init__(self, responses: list[httpx.Response] | None = None, *,
                 pages: list[list[dict]] | None = None) -> None:
        self.responses, self.pages, self.requests = responses or [], pages, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.responses:
            item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
            if isinstance(item, Exception):
                raise item
            return item
        page = int(request.url.params["page"])
        rows = self.pages[page] if page < len(self.pages) else []
        return httpx.Response(200, json={"content": rows})

    def factory(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def _json(rows: list[dict], status: int = 200) -> httpx.Response:
    return httpx.Response(status, json={"content": rows})


@pytest.fixture(autouse=True)
def _pin_dns(monkeypatch):
    """Only the DNS/SSRF pin is faked — the rest of the gateway runs for real."""
    from services.runtime.tools import http_gateway

    async def fake_pin(client, url, *, trusted, allow_public_http):
        return "203.0.113.10"
    monkeypatch.setattr(http_gateway, "_resolve_pinned", fake_pin)


def _ctx(store: FakeStore | None = None) -> dict:
    return {"run_id": None, "task_id": "s01a", "store": store or FakeStore(),
            "tenant_id": "t1", "inputs": {"initiator": "hr.user", "_run_chain": "t1"}}


def _run(portal: Portal, api: FakeSessionApi, refresh: FakeRefresh | None = None,
         params: dict | None = None, ctx: dict | None = None,
         sleep: Any = None) -> dict:
    return asyncio.run(psa.portal_session_api(
        ctx or _ctx(), run_id=None,
        fetch={"source": "live", "access_method": "portal_session_api",
               "params": params or _params()},
        _client_factory=portal.factory, _session_api=api,
        _refresh=refresh or FakeRefresh(None), _sleep=sleep or _no_sleep))


async def _no_sleep(delay: float) -> None:
    return None


def _metric(portal: str, outcome: str) -> float:
    return psa.SESSION_API_FETCH.labels(portal=portal, outcome=outcome)._value.get()


# ── capability registry ─────────────────────────────────────────────────────


def test_capability_registered_with_object_query():
    cap = live_capability("portal_session_api")
    assert cap is not None and cap.needs_session and cap.generic_resolvable
    assert cap.session_role == "fetch.portal_api" and cap.allow_empty
    assert cap.activity_name == "portal_session_api"
    _, clean = validate_live_config("portal_session_api", _params())
    assert clean["query"]["search"]["owner"] == "{{session.claim.ui.login}}"
    with pytest.raises(FetchConfigError):
        validate_live_config("portal_session_api", _params(query=["not", "a", "dict"]))
    with pytest.raises(FetchConfigError):
        validate_live_config("portal_session_api", {"portal": "econtract"})


# ── pure helpers ─────────────────────────────────────────────────────────────


def test_pick_token_cookie_prefers_host_match_and_latest_exp():
    older, newer, foreign = _jwt(600), _jwt(5000), _jwt(99999)
    cookies = [
        {"name": "access_token", "value": older, "domain": HOST},
        {"name": "access_token", "value": newer, "domain": ".example.test"},
        {"name": "access_token", "value": foreign, "domain": "evil.example.org"},
        {"name": "other", "value": _jwt(999999), "domain": HOST},
    ]
    assert psa.pick_token_cookie(cookies, name="access_token", host=HOST)["value"] == newer
    only_host = cookies[:1] + cookies[2:]
    assert psa.pick_token_cookie(only_host, name="access_token", host=HOST)["value"] == older


def test_pick_token_cookie_missing_raises():
    with pytest.raises(psa.PortalSessionError, match="token_cookie_missing"):
        psa.pick_token_cookie([{"name": "access_token", "value": FRESH,
                                "domain": "evil.example.org"}],
                              name="access_token", host=HOST)


def test_token_claims_rejects_non_jwt():
    assert psa.token_claims(FRESH)["ui"]["login"] == EMAIL
    with pytest.raises(psa.PortalSessionError, match="token_not_jwt") as exc:
        psa.token_claims(COOKIE_VALUE)
    assert COOKIE_VALUE not in str(exc.value)


def test_token_fresh_margin():
    now = 1_000_000.0
    assert psa.token_fresh({"exp": now + 299}, now=now) is False
    assert psa.token_fresh({"exp": now + 301}, now=now) is True
    assert psa.token_fresh({}, now=now) is False
    assert psa.token_fresh({"exp": "soon"}, now=now) is False


def test_fill_claims_reads_nested_and_missing_raises():
    claims = {"ui": {"login": EMAIL, "orgIn": ["A", "B"]}}
    out = psa.fill_claims({"search": {"owner": "{{session.claim.ui.login}}",
                                      "orgIn": "{{ session.claim.ui.orgIn }}"},
                           "q": "by {{session.claim.ui.login}}", "sort": "x"}, claims)
    assert out == {"search": {"owner": EMAIL, "orgIn": ["A", "B"]},
                   "q": f"by {EMAIL}", "sort": "x"}
    with pytest.raises(psa.PortalSessionError, match="claim_missing:ui.nope"):
        psa.fill_claims({"a": "{{session.claim.ui.nope}}"}, claims)
    # an empty claim would silently widen the filter (owner="") — refused too
    with pytest.raises(psa.PortalSessionError, match="claim_missing:ui.login"):
        psa.fill_claims({"a": "{{session.claim.ui.login}}"}, {"ui": {"login": ""}})


def test_encode_query_dumps_objects_compact():
    assert psa.encode_query({"search": {"a": 1}}) == {"search": "{\"a\":1}"}
    assert psa.encode_query({"ids": [1, 2], "n": 3, "s": "x", "b": True, "z": None}) == {
        "ids": "[1,2]", "n": "3", "s": "x", "b": "true"}


def test_rows_at_missing_path_lists_keys():
    assert psa.rows_at({"data": {"content": [{"a": 1}]}}, "data.content") == [{"a": 1}]
    assert psa.rows_at({"content": []}, "content") == []
    body = {f"k{i:02d}": i for i in range(15)}
    with pytest.raises(psa.PortalSessionError) as exc:
        psa.rows_at(body, "content")
    msg = str(exc.value)
    assert "k00" in msg and "k09" in msg and "k10" not in msg
    with pytest.raises(psa.PortalSessionError):
        psa.rows_at({"content": [1, 2]}, "content")


def test_rows_path_dot_reads_a_bare_list_body():
    """T-6: eContract answers its lists as a bare JSON array — ``rows_path: "."``."""
    assert psa.rows_at([{"a": 1}, {"a": 2}], ".") == [{"a": 1}, {"a": 2}]
    assert psa.rows_at([], ".") == []
    with pytest.raises(psa.PortalSessionError, match="rows_path_missing:content; khoá cấp 1: list"):
        psa.rows_at([{"a": 1}], "content")
    with pytest.raises(psa.PortalSessionError, match="rows_not_objects"):
        psa.rows_at({"a": 1}, ".")
    # a bare list carries no total: a full page means "rows may remain" (fail loud on max_pages)
    assert psa.more_rows([{"a": 1}], ".", pages=1, rows=1) is True


def test_same_origin():
    assert psa.same_origin(f"https://{HOST}/app/x?y=1", LOGIN_URL)
    assert psa.same_origin(f"https://{HOST.upper()}:443/a", LOGIN_URL)
    assert not psa.same_origin(f"http://{HOST}/a", LOGIN_URL)
    assert not psa.same_origin(f"https://{HOST}:8443/a", LOGIN_URL)
    assert not psa.same_origin("https://evil.example.org/a", LOGIN_URL)
    assert not psa.same_origin("not a url", LOGIN_URL)


# ── activity ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("over", [
    {"path": "https://evil.example.org/api"},
    {"path": "//evil.example.org/api"},
    {"refresh_url": "https://evil.example.org/app/"},
])
def test_cross_origin_refused_before_call(over):
    portal, api = Portal([_json([])]), FakeSessionApi([_payload(FRESH)])
    with pytest.raises(psa.PortalSessionError, match="cross_origin"):
        _run(portal, api, params=_params(**over))
    assert portal.requests == [] and api.read_calls == []


def test_fresh_token_no_browser():
    portal = Portal(pages=[[{"id": 1}]])
    api, refresh, store = FakeSessionApi([_payload(FRESH)]), FakeRefresh(None), FakeStore()
    before = _metric("econtract", "ok")
    out = _run(portal, api, refresh, ctx=_ctx(store))
    assert out == {"records": [{"id": 1}]}
    assert refresh.calls == [] and api.writes == []
    assert api.key_calls == [{"tenant_id": "t1", "owner": "hr.user",
                              "source_system": "econtract"}]
    assert api.read_calls[0]["on_behalf_of"] == "hr.user"
    (req,) = portal.requests
    assert req.headers["host"] == HOST and req.headers["accept"] == "application/json"
    assert json.loads(req.url.params["search"]) == {"owner": EMAIL, "orgIn": ["ORG1"]}
    assert req.url.params["page"] == "0" and req.url.params["size"] == "2"
    cookie = req.headers["cookie"]
    assert f"access_token={FRESH}" in cookie and f"SID={COOKIE_VALUE}" in cookie
    assert "LEAKME" not in cookie and cookie.count("access_token=") == 1
    assert _metric("econtract", "ok") == before + 1
    (audit,) = store.audits
    assert audit["event_type"] == "session_api.read"
    assert audit["payload"] == {"portal": "econtract", "rows": 1, "pages": 1,
                                "refreshed": False}


def test_expired_token_is_sent_then_401_refreshes_in_browser_once():
    """R-3 (2026-11-23): no refresh ahead of time by ``exp`` — the request goes out with
    the expired token; only the portal's logged-out answer opens the browser."""
    portal = Portal([httpx.Response(401), _json([{"id": 1}])])
    api, refresh = FakeSessionApi([_payload(EXPIRED, 7)]), FakeRefresh(_state(FRESH2))
    before = _metric("econtract", "refreshed")
    assert _run(portal, api, refresh) == {"records": [{"id": 1}]}
    (call,) = refresh.calls
    assert call["url"] == f"https://{HOST}/app/" and call["token_cookie"] == "access_token"
    assert call["host"] == HOST
    (write,) = api.writes
    host_only = {"cookies": _state(FRESH2)["cookies"][:2], "origins": []}
    assert write["expected_generation"] == 7 and write["storage_state"] == host_only
    assert f"access_token={EXPIRED}" in portal.requests[0].headers["cookie"]
    assert f"access_token={FRESH2}" in portal.requests[1].headers["cookie"]
    assert _metric("econtract", "refreshed") == before + 1


def test_refresh_timeout_parks_awaiting_login():
    portal, api = Portal([httpx.Response(401)]), FakeSessionApi([_payload(EXPIRED)])
    before = _metric("econtract", "awaiting_login")
    with pytest.raises(AwaitingLoginError):
        _run(portal, api, FakeRefresh(None))
    assert len(portal.requests) == 1 and api.writes == []
    assert _metric("econtract", "awaiting_login") == before + 1


def test_no_own_session_parks_with_portal_title(monkeypatch):
    from services.runtime import session_resume

    parked: list[dict] = []

    async def fake_park(store, **kw):
        parked.append(kw)
    monkeypatch.setattr(session_resume, "park_login_wait", fake_park)
    portal, api = Portal([_json([])]), FakeSessionApi([_payload(FRESH)], key=None)
    with pytest.raises(AwaitingLoginError):
        _run(portal, api)
    assert parked[0]["title"] == "Cần đăng nhập eContract"
    assert parked[0]["source_system"] == "econtract" and parked[0]["on_behalf_of"] == "hr.user"
    assert api.read_calls == [] and portal.requests == []


def test_401_then_refresh_then_200():
    portal = Portal([httpx.Response(401), _json([{"id": 9}])])
    api, refresh = FakeSessionApi([_payload(FRESH, 3)]), FakeRefresh(_state(FRESH2))
    assert _run(portal, api, refresh) == {"records": [{"id": 9}]}
    assert len(refresh.calls) == 1 and api.writes[0]["expected_generation"] == 3
    assert f"access_token={FRESH}" in portal.requests[0].headers["cookie"]
    assert f"access_token={FRESH2}" in portal.requests[1].headers["cookie"]


def test_401_twice_parks():
    portal = Portal([httpx.Response(401)])
    api, refresh = FakeSessionApi([_payload(FRESH)]), FakeRefresh(_state(FRESH2))
    with pytest.raises(AwaitingLoginError):
        _run(portal, api, refresh)
    assert len(portal.requests) == 2 and len(refresh.calls) == 1


def test_html_200_treated_as_logged_out():
    html = httpx.Response(200, text="<html>login</html>",
                          headers={"content-type": "text/html; charset=utf-8"})
    portal = Portal([html, _json([{"id": 5}])])
    api, refresh = FakeSessionApi([_payload(FRESH)]), FakeRefresh(_state(FRESH2))
    assert _run(portal, api, refresh) == {"records": [{"id": 5}]}
    assert len(refresh.calls) == 1 and len(portal.requests) == 2
    with pytest.raises(AwaitingLoginError):
        _run(Portal([html]), FakeSessionApi([_payload(FRESH)]), FakeRefresh(_state(FRESH2)))


def test_empty_list_is_valid(monkeypatch):
    from services.runtime.activities import REGISTRY
    from services.runtime.activities.live_resolver import resolve_live_fetch_data

    assert _run(Portal([_json([])]), FakeSessionApi([_payload(FRESH)])) == {"records": []}
    seamed = functools.partial(psa.portal_session_api,
                               _client_factory=Portal([_json([])]).factory,
                               _session_api=FakeSessionApi([_payload(FRESH)]),
                               _refresh=FakeRefresh(None))
    monkeypatch.setitem(REGISTRY, "portal_session_api", seamed)
    spec = {"operations": [{"kind": "fetch", "id": "s01a", "params": {
        "source": "live", "access_method": "portal_session_api", "params": _params()}}]}
    ctx = _ctx()
    out = asyncio.run(resolve_live_fetch_data(
        spec, {}, run_id=None, task_id="s01a", inputs=ctx["inputs"], store=ctx["store"],
        tenant_id="t1"))
    frame = out["fetch_data"]["s01a"]
    assert len(frame) == 0


def test_paging_stops_short_page_and_max_pages_raises():
    portal = Portal(pages=[[{"i": 1}, {"i": 2}], [{"i": 3}, {"i": 4}], [{"i": 5}]])
    out = _run(portal, FakeSessionApi([_payload(FRESH)]))
    assert [r["i"] for r in out["records"]] == [1, 2, 3, 4, 5]
    assert [r.url.params["page"] for r in portal.requests] == ["0", "1", "2"]
    full = Portal(pages=[[{"i": n}, {"i": n}] for n in range(10)])
    with pytest.raises(psa.PortalSessionError, match="max_pages"):
        _run(full, FakeSessionApi([_payload(FRESH)]), params=_params(max_pages=2))
    assert len(full.requests) == 2
    with pytest.raises(psa.PortalSessionError, match="max_rows"):
        _run(Portal(pages=[[{"i": n}, {"i": n}] for n in range(10)]),
             FakeSessionApi([_payload(FRESH)]), params=_params(max_rows=3))


def test_defaults_applied_when_params_omit_limits():
    portal = Portal(pages=[[{"i": 1}]])
    params = {k: v for k, v in _params().items()
              if k not in ("page_size", "max_pages", "max_rows")}
    _run(portal, FakeSessionApi([_payload(FRESH)]), params=params)
    assert portal.requests[0].url.params["size"] == "50"


def test_write_conflict_rereads_session():
    conflict = RuntimeSessionError(409, "SESSION_GENERATION_CONFLICT")
    portal = Portal([httpx.Response(401), _json([{"id": 1}])])
    api = FakeSessionApi([_payload(EXPIRED, 7), _payload(FRESH2, 8)], write_exc=conflict)
    assert _run(portal, api, FakeRefresh(_state(FRESH))) == {"records": [{"id": 1}]}
    assert len(api.read_calls) == 2 and len(api.writes) == 1
    assert f"access_token={FRESH2}" in portal.requests[1].headers["cookie"]
    stale = FakeSessionApi([_payload(EXPIRED, 7), _payload(EXPIRED, 8)], write_exc=conflict)
    with pytest.raises(AwaitingLoginError):
        _run(Portal([httpx.Response(401)]), stale, FakeRefresh(_state(FRESH)))
    assert len(stale.read_calls) == 2


def test_no_secret_in_logs(caplog):
    caplog.set_level(logging.DEBUG)
    html = httpx.Response(200, text="<html/>", headers={"content-type": "text/html"})
    cases = [
        (Portal([httpx.Response(401)]), [_payload(FRESH)], _state(FRESH2), {}),
        (Portal([html]), [_payload(FRESH)], _state(FRESH2), {}),
        (Portal([httpx.Response(401)]), [_payload(EXPIRED)], None, {}),
        (Portal([httpx.Response(500)]), [_payload(FRESH)], None, {}),
        (Portal([httpx.Response(200, json={"items": []})]), [_payload(FRESH)], None, {}),
        (Portal([_json([])]), [_payload(FRESH)], None,
         {"query": {"o": "{{session.claim.ui.missing}}"}}),
        (Portal([_json([])]), [_payload(FRESH)], None, {"path": "https://evil.example.org/"}),
        (Portal(pages=[[{"i": 1}, {"i": 2}]] * 9), [_payload(FRESH)], None, {"max_pages": 1}),
    ]
    messages = []
    for portal, reads, new_state, over in cases:
        with pytest.raises(Exception) as exc:
            _run(portal, FakeSessionApi(reads), FakeRefresh(new_state), params=_params(**over))
        messages.append(str(exc.value))
    # a non-JWT token cookie: refused without echoing its value
    with pytest.raises(psa.PortalSessionError) as exc:
        _run(Portal([_json([])]), FakeSessionApi(
            [{"storage_state": {"cookies": [{"name": "access_token", "value": COOKIE_VALUE,
                                             "domain": HOST}]}, "credential_generation": 1}]))
    messages.append(str(exc.value))
    text = caplog.text + "\n".join(messages)
    for secret in (FRESH, FRESH2, EXPIRED, COOKIE_VALUE, EMAIL, "LEAKME",
                   FRESH.split(".")[1]):
        assert secret not in text
    assert "x%40example.com" not in text


# ── browser refresh (no page action, bounded wait) ───────────────────────────


class FakeContext:
    def __init__(self, cookie_rounds: list[list[dict]],
                 goto_exc: Exception | None = None) -> None:
        self.rounds, self.polls, self.goto = cookie_rounds, 0, []
        self.goto_exc = goto_exc

    async def new_page(self):
        ctx = self

        class Page:
            async def goto(self, url, **kw):
                ctx.goto.append(url)
                if ctx.goto_exc is not None:
                    raise ctx.goto_exc
        return Page()

    async def cookies(self):
        self.polls += 1
        return self.rounds[min(self.polls, len(self.rounds)) - 1]

    async def storage_state(self):
        return {"cookies": self.rounds[min(self.polls, len(self.rounds)) - 1], "origins": []}


class FakeBrowser:
    def __init__(self, context: FakeContext) -> None:
        self.context, self.kwargs = context, None

    async def new_context(self, **kw):
        self.kwargs = kw
        return self.context


def _browser_factory(browser: FakeBrowser):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def open_browser():
        yield browser
    return open_browser


def test_refresh_returns_state_once_token_fresh():
    stale = [{"name": "access_token", "value": EXPIRED, "domain": HOST}]
    fresh = [{"name": "access_token", "value": FRESH, "domain": HOST}]
    ctx = FakeContext([stale, stale, fresh])
    browser = FakeBrowser(ctx)
    out = asyncio.run(psr.refresh_storage_state(
        {"cookies": stale}, url=f"https://{HOST}/app/", token_cookie="access_token",
        host=HOST, timeout_s=5, poll_s=0.001, _open_browser=_browser_factory(browser)))
    assert out == {"cookies": fresh, "origins": []}
    assert browser.kwargs["storage_state"] == {"cookies": stale}
    assert ctx.goto == [f"https://{HOST}/app/"] and ctx.polls == 3


def test_refresh_timeout_returns_none():
    stale = [{"name": "access_token", "value": EXPIRED, "domain": HOST}]
    ctx = FakeContext([stale])
    out = asyncio.run(psr.refresh_storage_state(
        {"cookies": stale}, url=f"https://{HOST}/app/", token_cookie="access_token",
        host=HOST, timeout_s=0.05, poll_s=0.01,
        _open_browser=_browser_factory(FakeBrowser(ctx))))
    assert out is None and ctx.polls >= 2


def test_refresh_navigation_timeout_returns_none():
    from playwright.async_api import TimeoutError as PlaywrightTimeout

    ctx = FakeContext([[]], goto_exc=PlaywrightTimeout("Timeout 30000ms exceeded"))
    out = asyncio.run(psr.refresh_storage_state(
        {"cookies": []}, url=f"https://{HOST}/app/", token_cookie="access_token",
        host=HOST, timeout_s=1, poll_s=0.01, _open_browser=_browser_factory(FakeBrowser(ctx))))
    assert out is None and ctx.polls == 0


def test_refresh_navigation_infra_error_raises_not_none():
    from playwright.async_api import Error as PlaywrightError

    ctx = FakeContext([[]], goto_exc=PlaywrightError("net::ERR_NAME_NOT_RESOLVED"))
    with pytest.raises(RuntimeError, match="navigation failed") as exc:
        asyncio.run(psr.refresh_storage_state(
            {"cookies": []}, url=f"https://{HOST}/app/", token_cookie="access_token",
            host=HOST, timeout_s=1, poll_s=0.01,
            _open_browser=_browser_factory(FakeBrowser(ctx))))
    assert type(exc.value) is RuntimeError and ctx.polls == 0


# ── fix round 1: token cookie, R-1 retry, error classes, host-only write, max_pages ─


def test_duplicate_token_cookie_sends_only_the_picked_one():
    old, new = _jwt(-60, jti="old"), _jwt(3600, jti="new")
    payload = {"storage_state": {"cookies": [
        {"name": "access_token", "value": old, "domain": ".example.test", "path": "/"},
        {"name": "access_token", "value": new, "domain": HOST, "path": "/"},
        {"name": "SID", "value": COOKIE_VALUE, "domain": f".{HOST}", "path": "/"},
    ], "origins": []}, "credential_generation": 1}
    portal, refresh = Portal(pages=[[{"id": 1}]]), FakeRefresh(None)
    assert _run(portal, FakeSessionApi([payload]), refresh) == {"records": [{"id": 1}]}
    assert refresh.calls == []  # freshness was judged on NEW …
    cookie = portal.requests[0].headers["cookie"]
    assert cookie.count("access_token=") == 1 and f"access_token={new}" in cookie
    assert old not in cookie and f"SID={COOKIE_VALUE}" in cookie  # … and NEW is what is sent


class _Sleeps:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def test_5xx_retried_with_jitter_then_succeeds():
    portal, sleeps = Portal([httpx.Response(503), httpx.Response(503),
                             _json([{"id": 1}])]), _Sleeps()
    assert _run(portal, FakeSessionApi([_payload(FRESH)]), sleep=sleeps) == {
        "records": [{"id": 1}]}
    assert len(portal.requests) == 3 and len(sleeps.delays) == 2
    assert 0.5 <= sleeps.delays[0] <= 1.0 and 1.0 <= sleeps.delays[1] <= 2.0


def test_network_error_retried_then_succeeds():
    portal, sleeps = Portal([httpx.ConnectError("boom"), _json([{"id": 2}])]), _Sleeps()
    assert _run(portal, FakeSessionApi([_payload(FRESH)]), sleep=sleeps) == {
        "records": [{"id": 2}]}
    assert len(portal.requests) == 2 and len(sleeps.delays) == 1


@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.ConnectError("boom")])
def test_5xx_or_network_three_times_fails_loud_retryable(failure):
    portal, sleeps = Portal([failure]), _Sleeps()
    with pytest.raises(RuntimeError, match="lỗi sau 3 lần") as exc:
        _run(portal, FakeSessionApi([_payload(FRESH)]), sleep=sleeps)
    assert type(exc.value) is RuntimeError  # retryable, not a PortalSessionError
    assert len(portal.requests) == 3 and len(sleeps.delays) == 2


@pytest.mark.parametrize("failure", [
    ApiFetchError("blocked", reason="ssrf"),
    ApiFetchError("too big", reason="oversize"),
    httpx.Response(302, headers={"location": f"https://{HOST}/app/login"}),
])
def test_gateway_refusal_not_retried_and_deterministic(failure):
    portal, sleeps = Portal([failure]), _Sleeps()
    with pytest.raises(psa.PortalSessionError) as exc:
        _run(portal, FakeSessionApi([_payload(FRESH)]), sleep=sleeps)
    assert str(exc.value).split(":")[0] in ("ssrf", "oversize", "redirect")
    assert len(portal.requests) == 1 and sleeps.delays == []


@pytest.mark.parametrize("status,code", [(403, "SESSION_NOT_OWNER"),
                                         (422, "COOKIE_DOMAIN_MISMATCH")])
def test_session_write_4xx_is_deterministic(status, code):
    api = FakeSessionApi([_payload(EXPIRED)], write_exc=RuntimeSessionError(status, code))
    refresh = FakeRefresh(_state(FRESH2))
    with pytest.raises(psa.PortalSessionError, match=f"{status} {code}"):
        _run(Portal([httpx.Response(401)]), api, refresh)
    assert len(api.writes) == 1 and len(refresh.calls) == 1


def test_session_write_5xx_stays_retryable():
    api = FakeSessionApi([_payload(EXPIRED)],
                         write_exc=RuntimeSessionError(503, "UNAVAILABLE"))
    with pytest.raises(RuntimeError) as exc:
        _run(Portal([httpx.Response(401)]), api, FakeRefresh(_state(FRESH2)))
    assert type(exc.value) is RuntimeError


@pytest.mark.parametrize("status,deterministic", [(404, True), (403, True), (503, False)])
def test_session_read_error_classes(status, deterministic):
    api = FakeSessionApi([], read_exc=RuntimeSessionError(status, "X"))
    portal = Portal([_json([])])
    with pytest.raises(Exception) as exc:
        _run(portal, api)
    expected = psa.PortalSessionError if deterministic else RuntimeError
    assert type(exc.value) is expected and portal.requests == []


def test_refresh_output_written_with_portal_cookies_and_origin_only():
    portal_origin, idp = f"https://{HOST}", "https://sso.example.org"
    refreshed = {"cookies": [
        {"name": "access_token", "value": FRESH2, "domain": HOST, "path": "/"},
        {"name": "SID", "value": COOKIE_VALUE, "domain": f".{HOST}", "path": "/"},
        {"name": "KEYCLOAK_SESSION", "value": "IDP-COOKIE", "domain": "sso.example.org"},
        {"name": "_ga", "value": "GA-COOKIE", "domain": ".example.org"},
    ], "origins": [{"origin": portal_origin, "localStorage": [{"name": "k", "value": "v"}]},
                   {"origin": idp, "localStorage": [{"name": "k", "value": "idp"}]}]}
    api = FakeSessionApi([_payload(EXPIRED)])
    _run(Portal([httpx.Response(401), _json([{"id": 1}])]), api, FakeRefresh(refreshed))
    (write,) = api.writes
    written = write["storage_state"]
    assert [c["name"] for c in written["cookies"]] == ["access_token", "SID"]
    assert [o["origin"] for o in written["origins"]] == [portal_origin]
    assert "IDP-COOKIE" not in json.dumps(written) and "GA-COOKIE" not in json.dumps(written)


def _paged(*bodies: dict) -> Portal:
    return Portal([httpx.Response(200, json=b) for b in bodies])


@pytest.mark.parametrize("extra", [{"last": True}, {"totalPages": 2}, {"totalElements": 4}])
def test_max_pages_full_last_page_with_total_saying_end_is_clean(extra):
    portal = _paged({"content": [{"i": 1}, {"i": 2}], "last": False},
                    {"content": [{"i": 3}, {"i": 4}], **extra})
    out = _run(portal, FakeSessionApi([_payload(FRESH)]),
               params=_params(max_pages=2))
    assert [r["i"] for r in out["records"]] == [1, 2, 3, 4] and len(portal.requests) == 2


def test_max_pages_total_beside_nested_rows_is_read():
    portal = _paged({"data": {"content": [{"i": 1}, {"i": 2}], "last": True}})
    out = _run(portal, FakeSessionApi([_payload(FRESH)]),
               params=_params(max_pages=1, rows_path="data.content"))
    assert len(out["records"]) == 2


@pytest.mark.parametrize("extra", [{}, {"last": False}, {"totalPages": 3}])
def test_max_pages_full_last_page_with_rows_left_raises(extra):
    portal = _paged({"content": [{"i": 1}, {"i": 2}], **extra})
    with pytest.raises(psa.PortalSessionError, match="max_pages: vẫn còn dòng sau 2 trang"):
        _run(portal, FakeSessionApi([_payload(FRESH)]), params=_params(max_pages=2))
    assert len(portal.requests) == 2


# ── domain_match: single-label (public-suffix) domains never match (HR-07b M-1) ──

@pytest.mark.parametrize("domain", ["com", ".com", "localhost", ".localhost", "", None, "."])
def test_domain_match_rejects_single_label_domains(domain):
    from services.runtime.activities.portal_session_helpers import domain_match
    assert domain_match("econtract.fpt.com", domain) is False
    assert domain_match("localhost", domain) is False


@pytest.mark.parametrize("domain", [".fpt.com", "fpt.com", "econtract.fpt.com",
                                    ".econtract.fpt.com", "ECONTRACT.FPT.COM"])
def test_domain_match_keeps_the_portal_and_its_parent_domain(domain):
    from services.runtime.activities.portal_session_helpers import domain_match
    assert domain_match("econtract.fpt.com", domain) is True


def test_domain_match_rejects_lookalikes():
    from services.runtime.activities.portal_session_helpers import domain_match
    for domain in ("evilfpt.com", "econtract.fpt.com.evil.io", "other.fpt.com"):
        assert domain_match("econtract.fpt.com", domain) is False, domain
