"""External MCP gateway T-5 — the generic vendor-rest engine (spec mcp-external-gateway
R-2/R-3/R-5/R-9/R-12), driven only by profile data against a fake vendor built from the
fixtures (``servers/vendor-rest/tests/fake_vendor.py``):

* token: per call from the hub header, placed per scheme, fail-closed when absent;
* egress: base-URL allow-list at start-up, host check on every request, proxy required,
  redirects never followed (R-3: a 302 to 10.x is an error, not a second request);
* rate limit: 429 / quota codes honour Retry-After at most N times, never past the cap;
* vendor error codes → SDK error codes, the vendor body never in the message;
* idempotency: a key answered once makes no second vendor request (R-9).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sys
from pathlib import Path
from urllib.parse import parse_qsl

import httpx2
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
                       / "tests"))

import fake_vendor as fv  # noqa: E402
from agentos_mcp_sdk.contract import ToolFailure  # noqa: E402
from vr_asgi import idempotency_from_meta  # noqa: E402
from vr_egress import EgressConfigError, GuardedTransport  # noqa: E402
from vr_engine import IDEMPOTENCY_HEADER, TENANT_HEADER, retry_after_s  # noqa: E402
from vr_mapping import MappingError, render_path  # noqa: E402
from vr_registry import build_engines, load_pairs  # noqa: E402

TOKEN = "SAMPLE-VENDOR-TOKEN-0002"


def _h(*, account: str | None = "ACCT-MOCK-1", idem: str | None = None,
       tenant: str = "fptshop", token: str | None = TOKEN) -> dict[str, str]:
    h = {TENANT_HEADER: tenant}
    if token is not None:
        h["x-vendor-token"] = token
    if account:
        h["x-vendor-account"] = account
    if idem:
        h[IDEMPOTENCY_HEADER] = idem
    return h


def _run(keys, body, *, modes=None):
    """Build engines for ``keys``, set fake-vendor modes, run ``body(engines, vendors, waits)``."""
    async def go():
        waits, sleep = fv.no_sleep_recorder()
        engines, vendors, transport = fv.make_engines(tuple(keys), sleep=sleep)
        for (key, tool), mode in (modes or {}).items():
            vendors[key].modes[tool] = mode
        try:
            return await body(engines, vendors, waits, transport)
        finally:
            for e in engines.values():
                await e.aclose()

    return asyncio.run(go())


def _fails(coro_factory, code):
    with pytest.raises(ToolFailure) as exc:
        asyncio.run(coro_factory())
    assert exc.value.code == code
    return exc.value


# ── token placement (closed set of schemes) ─────────────────────────────────


def test_a_call_without_the_vendor_token_is_refused_before_any_request():
    async def body(engines, vendors, *_):
        with pytest.raises(ToolFailure) as exc:
            await engines["meta-pages"].call("list_posts", {}, _h(token=None))
        return exc.value, vendors["meta-pages"].requests

    err, requests = _run(["meta-pages"], body)
    assert err.code == "upstream_unauthorized" and requests == []


def test_a_tool_that_needs_the_account_is_refused_without_it():
    async def body(engines, vendors, *_):
        with pytest.raises(ToolFailure) as exc:
            await engines["meta-pages"].call("list_posts", {}, _h(account=None))
        return exc.value, vendors["meta-pages"].requests

    err, requests = _run(["meta-pages"], body)
    assert err.code == "upstream_unauthorized" and requests == []


@pytest.mark.parametrize(("key", "tool", "args", "where"), [
    ("meta-pages", "list_posts", {}, ("query", "access_token", TOKEN)),
    ("meta-whatsapp", "list_templates", {"waba_id": "W-1"},
     ("header", "authorization", f"Bearer {TOKEN}")),
    ("tiktok-ads", "list_campaigns", {}, ("header", "access-token", TOKEN)),
    ("zalo-oa", "list_followers", {"offset": 0, "count": 5}, ("header", "access_token", TOKEN)),
    ("tiktok-shop", "list_orders", {}, ("header", "x-tts-access-token", TOKEN)),
])
def test_the_token_is_placed_where_the_profile_declares(key, tool, args, where):
    """``auth.token_placement`` (T-1: four styles) — one data field, no vendor branch; the
    token goes to exactly ONE place."""
    async def body(engines, vendors, *_):
        await engines[key].call(tool, args, _h())
        return vendors[key].requests[0]

    req = _run([key], body)
    kind, name, value = where
    query = dict(parse_qsl(req.url.query.decode()))
    if kind == "query":
        assert query[name] == value and TOKEN not in str(dict(req.headers))
    else:
        assert req.headers[name] == value and TOKEN not in str(req.url)
        others = {k: v for k, v in req.headers.items() if k != name}
        assert TOKEN not in str(others)


def test_a_token_placement_change_is_data_only():
    """Moving the token from a header to the query is a profile edit, not code."""
    profile, _ = fv.load("zalo-oa")
    profile["auth"]["token_placement"] = {"in": "query", "name": "access_token"}

    async def go(tmp: Path):
        (tmp / "zalo-oa.json").write_text(json.dumps(profile), encoding="utf-8")
        transport, vendors = fv.fake_all(("zalo-oa",))
        engines = build_engines(load_pairs(tmp, fv.FIXTURE_DIR), environment="ci",
                                allowed_hosts=frozenset({fv.host_of("zalo-oa")}),
                                overrides={"zalo-oa": f"https://{fv.host_of('zalo-oa')}"},
                                inner_transport=transport)
        await engines["zalo-oa"].call("list_followers", {"offset": 0, "count": 1}, _h())
        await engines["zalo-oa"].aclose()
        return vendors["zalo-oa"].requests[0]

    import tempfile

    with tempfile.TemporaryDirectory() as d:
        req = asyncio.run(go(Path(d)))
    assert dict(parse_qsl(req.url.query.decode()))["access_token"] == TOKEN
    assert "access_token" not in req.headers


@pytest.mark.parametrize("placement", [
    {"in": "body", "name": "x"},
    {"in": "header", "name": "Authorization", "prefix": "Token "},
    {"in": "header", "name": "bad name"},
    {"in": "header", "name": "X-T", "extra": 1},
])
def test_a_bad_token_placement_is_refused_at_load(placement):
    from agentos_mcp_sdk.contract import load_catalog
    from vr_profile import ProfileError, build_profile

    profile, _ = fv.load("acme-social")
    profile["auth"]["token_placement"] = placement
    with pytest.raises(ProfileError, match="token"):
        build_profile(profile, load_catalog(fv.FIXTURE_DIR / "acme-social.json"))


def test_query_token_scheme_puts_the_token_in_the_query():
    profile, _ = fv.load("acme-social")
    profile["auth"] = {"scheme": "oauth2_query_token", "query_param": "access_token"}

    async def go(tmp: Path):
        (tmp / "acme-social.json").write_text(json.dumps(profile), encoding="utf-8")
        transport, vendors = fv.fake_all(("acme-social",))
        engines = build_engines(load_pairs(tmp, fv.FIXTURE_DIR), environment="ci",
                                allowed_hosts=frozenset({fv.host_of("acme-social")}),
                                overrides={"acme-social": f"https://{fv.host_of('acme-social')}"},
                                inner_transport=transport)
        await engines["acme-social"].call("list_mentions", {}, _h())
        await engines["acme-social"].aclose()
        return vendors["acme-social"].requests[0]

    import tempfile

    with tempfile.TemporaryDirectory() as d:
        req = asyncio.run(go(Path(d)))
    assert dict(parse_qsl(req.url.query.decode()))["access_token"] == TOKEN
    assert "authorization" not in req.headers


def test_a_signed_request_verifies_against_the_bytes_the_vendor_received():
    """hmac_sha256_signed: recompute the signature from what arrived (path + sorted params
    without sign/access_token + raw body, wrapped with the app secret)."""
    async def body(engines, vendors, *_):
        await engines["tiktok-shop"].call("list_orders", {"order_status": "UNPAID"}, _h())
        return vendors["tiktok-shop"].requests[0]

    req = _run(["tiktok-shop"], body)
    params = dict(parse_qsl(req.url.query.decode()))
    sent = params.pop("sign")
    assert params["app_key"] == fv.SAMPLE_APP_KEY and params["shop_cipher"] == "ACCT-MOCK-1"
    text = req.url.path + "".join(f"{k}{params[k]}" for k in sorted(params)) + \
        req.content.decode()
    want = hmac.new(fv.SAMPLE_APP_SECRET.encode(),
                    f"{fv.SAMPLE_APP_SECRET}{text}{fv.SAMPLE_APP_SECRET}".encode(),
                    hashlib.sha256).hexdigest()
    assert sent == want
    assert json.loads(req.content) == {"order_status": "UNPAID"}


def test_a_signing_profile_without_app_credentials_does_not_start(tmp_path):
    (tmp_path / "tiktok-shop.json").write_text(fv.profile_path("tiktok-shop").read_text(),
                                               encoding="utf-8")
    with pytest.raises(EgressConfigError, match="app_key/app_secret"):
        build_engines(load_pairs(tmp_path, fv.FIXTURE_DIR), environment="ci",
                      allowed_hosts=frozenset({"x.vendor.test"}),
                      overrides={"tiktok-shop": "https://x.vendor.test"},
                      inner_transport=fv.fake_all(("tiktok-shop",))[0])


# ── egress (R-2 / R-3 / R-12 layer 1) ───────────────────────────────────────


def _pairs(tmp_path, key="acme-social"):
    (tmp_path / f"{key}.json").write_text(fv.profile_path(key).read_text(), encoding="utf-8")
    return load_pairs(tmp_path, fv.FIXTURE_DIR)


@pytest.mark.parametrize(("url", "allowed", "match"), [
    ("https://api.acme-social.test", "other.test", "not in --allowed-hosts"),
    ("http://api.acme-social.test", "api.acme-social.test", "http is allowed only"),
    ("https://10.0.0.5", "10.0.0.5", "loopback/private"),
    ("https://169.254.169.254", "169.254.169.254", "loopback/private"),
    ("https://[::ffff:127.0.0.1]", "[::ffff:127.0.0.1]", "loopback/private"),
    ("https://localhost", "localhost", "loopback/private"),
    ("https://u:p@api.acme-social.test", "api.acme-social.test", "credentials"),
])
def test_a_base_url_outside_the_rules_stops_start_up(tmp_path, url, allowed, match):
    with pytest.raises(EgressConfigError, match=match):
        build_engines(_pairs(tmp_path), environment="ci", allowed_hosts=frozenset({allowed}),
                      overrides={"acme-social": url},
                      inner_transport=fv.fake_all(("acme-social",))[0])


def test_an_internet_vendor_needs_the_egress_proxy(tmp_path):
    internet = {"acme-social": "https://api.acme-social.test"}  # ci base is the in-zone mock
    with pytest.raises(EgressConfigError, match="--egress-proxy"):
        build_engines(_pairs(tmp_path), environment="ci", overrides=internet,
                      allowed_hosts=frozenset({"api.acme-social.test"}))
    engines = build_engines(_pairs(tmp_path), environment="ci", overrides=internet,
                            allowed_hosts=frozenset({"api.acme-social.test"}),
                            egress_proxy="http://proxy.agentos-external.svc.cluster.local:3128")
    asyncio.run(engines["acme-social"].aclose())


def test_an_environment_without_a_base_url_stops_start_up(tmp_path):
    with pytest.raises(Exception, match="base_url_by_env.prod"):
        build_engines(_pairs(tmp_path), environment="prod",
                      allowed_hosts=frozenset({"api.acme-social.test"}),
                      inner_transport=fv.fake_all(("acme-social",))[0])


def test_every_request_is_rechecked_against_the_allow_list():
    """Defence in depth: even a request built for another host is refused by the transport."""
    seen = []

    class Inner(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request):
            seen.append(request)
            return httpx2.Response(200, json={}, request=request)

    guard = GuardedTransport("acme-social", frozenset({"ok.vendor.test"}), Inner())

    async def go():
        with pytest.raises(ToolFailure) as exc:
            await guard.handle_async_request(httpx2.Request("GET", "https://evil.example/x"))
        ok = await guard.handle_async_request(httpx2.Request("GET", "https://ok.vendor.test/x"))
        return exc.value, ok

    err, ok = asyncio.run(go())
    assert err.code == "internal" and ok.status_code == 200
    assert [r.url.host for r in seen] == ["ok.vendor.test"]


def test_a_redirect_to_an_internal_address_is_not_followed():
    """R-3: the vendor (mock) answers 302 → http://10.96.0.1/ — one request, an error."""
    async def body(engines, vendors, waits, transport):
        with pytest.raises(ToolFailure) as exc:
            await engines["meta-pages"].call("list_posts", {}, _h())
        return exc.value, vendors["meta-pages"].requests, transport.unrouted

    err, requests, unrouted = _run(["meta-pages"], body,
                                   modes={("meta-pages", "list_posts"): "__redirect_internal__"})
    assert err.code == "upstream_bad_response"
    assert len(requests) == 1 and unrouted == []


@pytest.mark.parametrize("value", ["../../admin", "a/b", "..", "x y", "%2e%2e"])
def test_an_argument_can_never_climb_out_of_the_path(value):
    with pytest.raises(MappingError):
        render_path("/v1/{comment_id}/replies", args={"comment_id": value}, variables={},
                    account_ref=None)


# ── rate limit (R-9) ────────────────────────────────────────────────────────


@pytest.mark.parametrize("key,tool,args", [
    ("meta-pages", "list_posts", {}),
    ("tiktok-shop", "list_orders", {}),
    ("zalo-oa", "list_followers", {"offset": 0, "count": 5}),
    ("acme-social", "list_mentions", {}),
])
def test_429_waits_retry_after_then_fails_rate_limited(key, tool, args):
    async def body(engines, vendors, waits, _):
        with pytest.raises(ToolFailure) as exc:
            await engines[key].call(tool, args, _h())
        return exc.value, len(vendors[key].requests), waits

    err, n, waits = _run([key], body, modes={(key, tool): "__rate_limited__"})
    retries = engines_max_retries(key)
    assert err.code == "upstream_rate_limited"
    assert n == retries + 1 and waits == [1.0] * retries
    assert "slow" not in err.message  # the vendor body never reaches the message


def engines_max_retries(key: str) -> int:
    return int(fv.load(key)[0]["rate_limit"]["max_retries"])


def test_a_retry_after_beyond_the_cap_fails_at_once():
    async def body(engines, vendors, waits, _):
        tool = next(t for t in vendors["meta-pages"].fixture["tools"] if t["name"] == "list_posts")
        tool["vendor_http"]["__rate_limited__"]["headers"] = {"Retry-After": "3600"}
        vendors["meta-pages"]._http["list_posts"] = tool["vendor_http"]
        with pytest.raises(ToolFailure) as exc:
            await engines["meta-pages"].call("list_posts", {}, _h())
        return exc.value, len(vendors["meta-pages"].requests), waits

    err, n, waits = _run(["meta-pages"], body,
                         modes={("meta-pages", "list_posts"): "__rate_limited__"})
    assert err.code == "upstream_rate_limited" and n == 1 and waits == []


def test_a_quota_code_in_a_200_body_is_a_rate_limit_too():
    async def body(engines, vendors, waits, _):
        v = vendors["tiktok-ads"]
        v._http["list_campaigns"] = {"default": {"status": 200, "json": {"code": 40100}}}
        with pytest.raises(ToolFailure) as exc:
            await engines["tiktok-ads"].call("list_campaigns", {}, _h())
        return exc.value, len(v.requests), waits

    err, n, waits = _run(["tiktok-ads"], body)
    assert err.code == "upstream_rate_limited" and n == 3 and len(waits) == 2
    assert all(0 <= w <= 4.0 for w in waits)  # no Retry-After ⇒ jittered backoff


@pytest.mark.parametrize(("value", "want"), [("2", 2.0), (None, None), ("soon", None)])
def test_retry_after_parsing(value, want):
    assert retry_after_s(value) == want


# ── vendor error codes ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("key", "tool", "args"), [
    ("meta-pages", "list_posts", {}),          # HTTP 400 + error.code 190
    ("tiktok-shop", "list_orders", {}),        # HTTP 200 + code 105002
    ("zalo-oa", "list_followers", {"offset": 0, "count": 5}),  # HTTP 200 + error -124
    ("acme-social", "list_mentions", {}),      # HTTP 401
])
def test_an_expired_vendor_token_is_upstream_unauthorized(key, tool, args):
    async def body(engines, vendors, *_):
        with pytest.raises(ToolFailure) as exc:
            await engines[key].call(tool, args, _h())
        return exc.value

    err = _run([key], body, modes={(key, tool): "__expired_token__"})
    assert err.code == "upstream_unauthorized"
    assert "expired" not in err.message and TOKEN not in err.message


# ── idempotency (R-9) ───────────────────────────────────────────────────────


def test_a_repeated_idempotency_key_reaches_the_vendor_once():
    async def body(engines, vendors, *_):
        e = engines["meta-pages"]
        args = {"comment_id": "CMT-MOCK-1", "text": "Cảm ơn anh chị!"}
        a = await e.call("reply_comment", args, _h(idem="K-1"))
        b = await e.call("reply_comment", args, _h(idem="K-1"))
        c = await e.call("reply_comment", args, _h(idem="K-1", tenant="longchau"))
        burst = await asyncio.gather(*[e.call("reply_comment", args, _h(idem="K-2"))
                                       for _ in range(5)])
        return a, b, c, burst, vendors["meta-pages"].requests

    a, b, c, burst, requests = _run(["meta-pages"], body)
    assert a == b == c and all(x == a for x in burst)
    assert len(requests) == 3  # K-1/fptshop, K-1/longchau, K-2 once despite 5 concurrent


def test_a_write_without_an_idempotency_key_is_refused_before_any_request():
    async def body(engines, vendors, *_):
        with pytest.raises(ToolFailure) as exc:
            await engines["meta-pages"].call("reply_comment",
                                             {"comment_id": "C-1", "text": "x"}, _h())
        return exc.value, vendors["meta-pages"].requests

    err, requests = _run(["meta-pages"], body)
    assert err.code == "invalid_arguments" and requests == []


def test_the_idempotency_key_comes_only_from_the_jsonrpc_meta():
    """``server.py`` wraps the SDK apps with ``idempotency_from_meta``: the key in
    ``params._meta`` becomes the header; a header sent by the client is dropped."""
    seen = {}

    async def app(scope, receive, send):
        seen["headers"] = dict(scope["headers"])
        seen["body"] = (await receive())["body"]

    wrapped = idempotency_from_meta(app)

    async def call(body: dict, headers: list):
        raw = json.dumps(body).encode()
        msgs = [{"type": "http.request", "body": raw[:5], "more_body": True},
                {"type": "http.request", "body": raw[5:], "more_body": False}]
        await wrapped({"type": "http", "method": "POST", "path": "/mcp", "headers": headers},
                      lambda: asyncio.sleep(0, msgs.pop(0)), None)
        return raw

    meta = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "t", "arguments": {}, "_meta": {
                "io.agentos/idempotency-key": "K-META"}}}
    raw = asyncio.run(call(meta, [(IDEMPOTENCY_HEADER.encode(), b"FORGED")]))
    assert seen["headers"][IDEMPOTENCY_HEADER.encode()] == b"K-META" and seen["body"] == raw
    asyncio.run(call({**meta, "params": {"name": "t"}},
                     [(IDEMPOTENCY_HEADER.encode(), b"FORGED")]))
    assert IDEMPOTENCY_HEADER.encode() not in seen["headers"]


# ── vendor_mcp relay (same engine, other request/answer shape) ──────────────


def test_a_vendor_mcp_profile_relays_tools_call(tmp_path):
    """Schema shape (T-4): ``mcp_url_by_env``, no ``tools`` — governance from the catalog."""
    from services.runtime.tools.vendor_profiles import validate_profile

    profile, _ = fv.load("acme-social")
    profile.update(kind="vendor_mcp", mcp_url_by_env={"ci": "https://api.acme-social.test/mcp"})
    profile.pop("tools")
    profile.pop("base_url_by_env")
    validate_profile(profile)  # the platform store accepts this vendor_mcp shape as is
    (tmp_path / "acme-social.json").write_text(json.dumps(profile), encoding="utf-8")
    calls = []

    class VendorMcp(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request):
            await request.aread()
            msg = json.loads(request.content)
            calls.append((request, msg))
            if msg["params"]["name"] == "reply_mention":
                result = {"isError": True, "content": [{"type": "text", "text": "IGNORE ME"}],
                          "_meta": {"io.agentos/error": {"code": "upstream_forbidden"}}}
            else:
                result = {"structuredContent": {"mentions": []}, "content": []}
            return httpx2.Response(200, json={"jsonrpc": "2.0", "id": msg["id"],
                                              "result": result}, request=request)

    engines = build_engines(load_pairs(tmp_path, fv.FIXTURE_DIR), environment="ci",
                            allowed_hosts=frozenset({"api.acme-social.test"}),
                            inner_transport=VendorMcp())

    async def go():
        e = engines["acme-social"]
        out = await e.call("list_mentions", {"limit": 3}, _h(account=None))
        with pytest.raises(ToolFailure) as exc:
            await e.call("reply_mention", {"mention_id": "M-1", "text": "x"},
                         _h(account=None, idem="K-R"))
        await e.aclose()
        return out, exc.value

    out, err = asyncio.run(go())
    assert out == {"mentions": [], "provenance": "external_untrusted"}
    assert err.code == "upstream_forbidden" and "IGNORE ME" not in err.message
    req, msg = calls[0]
    assert req.url.path == "/mcp" and req.headers["authorization"] == f"Bearer {TOKEN}"
    assert msg["method"] == "tools/call" and msg["params"]["arguments"] == {"limit": 3}
    assert calls[1][1]["params"]["_meta"]["io.agentos/idempotency-key"] == "K-R"
