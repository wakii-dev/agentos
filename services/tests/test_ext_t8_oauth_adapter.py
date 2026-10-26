"""External MCP gateway T-8 — the adapter's hidden OAuth tools (spec mcp-external-gateway
§Design "Tool quản trị ẩn", R-5/R-13), driven only by profile DATA against canned vendor
token endpoints (no network, no real credential — every value is a SAMPLE placeholder).

Per profile: the authorize URL the browser opens, the code exchange (+ upgrade + account
listing), refresh and revoke — each request is asserted on the bytes the vendor received.
Plus the rules: PKCE when the profile says so, form encoding for RFC 6749 endpoints, the
host allow-list on every OAuth request, a vendor "200 + error code" refused, a non-opaque
account id never returned, the vendor body never in a message, no vendor name in code.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

ROOT = Path(__file__).resolve().parents[2]
ADAPTER = ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
sys.path.insert(0, str(ADAPTER / "tests"))

import fake_vendor as fv  # noqa: E402
from agentos_mcp_sdk.contract import ToolFailure, load_catalog  # noqa: E402
from vr_auth import AppCredentials  # noqa: E402
from vr_egress import EgressConfigError  # noqa: E402
from vr_oauth import CATALOG_PATH, OAUTH_SERVER_KEY, OAuthService, oauth_spec  # noqa: E402

CODE = "SAMPLE-AUTH-CODE-0001"
USER_TOKEN = "SAMPLE-USER-TOKEN-short"
LONG_TOKEN = "SAMPLE-USER-TOKEN-long"
PAGE_TOKEN = "SAMPLE-PAGE-TOKEN-0001"
ACCESS = "SAMPLE-ACCESS-TOKEN-0001"
REFRESH = "SAMPLE-REFRESH-TOKEN-0001"
REDIRECT = "https://portal.example.test/api/integrations/vendor-oauth/{key}/callback"
STATE = "S" * 43
APP = AppCredentials(fv.SAMPLE_APP_KEY, fv.SAMPLE_APP_SECRET)
OAUTH_KEYS = ("meta-pages", "meta-instagram", "tiktok-shop", "tiktok-ads", "zalo-oa",
              "acme-social")


class TokenVendors(httpx2.AsyncBaseTransport):
    """Canned token-endpoint answers by (method, host, path) + the fake API vendors."""

    def __init__(self, api: httpx2.AsyncBaseTransport) -> None:
        self.api = api
        self.routes: dict[tuple[str, str, str], list[tuple[int, object]]] = {}
        self.requests: list[httpx2.Request] = []

    def on(self, method: str, url: str, status: int, body: object) -> None:
        """Queue one answer; several ``on`` for one route answer in order (last repeats)."""
        parts = urlsplit(url)
        self.routes.setdefault((method, parts.hostname or "", parts.path), []).append(
            (status, body))

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        queue = self.routes.get((request.method, request.url.host, request.url.path))
        if queue:
            self.requests.append(request)
            status, body = queue.pop(0) if len(queue) > 1 else queue[0]
            return httpx2.Response(status, json=body, request=request)
        return await self.api.handle_async_request(request)


def _token_url(key: str) -> str:
    return fv.load(key)[0]["auth"]["oauth"]["token_url_by_env"]["ci"]


def _engines(keys, transport):
    """Engines exactly as the image builds them (``vr_registry``), on ``transport``."""
    import tempfile

    from vr_registry import build_engines, load_pairs

    with tempfile.TemporaryDirectory() as tmp:
        for key in keys:
            Path(tmp, f"{key}.json").write_text(fv.profile_path(key).read_text(encoding="utf-8"),
                                                encoding="utf-8")
        pairs = load_pairs(tmp, fv.FIXTURE_DIR)
    with tempfile.TemporaryDirectory() as apps:
        for key in keys:
            Path(apps, key).mkdir()
            Path(apps, key, "app_key").write_text(fv.SAMPLE_APP_KEY, encoding="utf-8")
            Path(apps, key, "app_secret").write_text(fv.SAMPLE_APP_SECRET, encoding="utf-8")
        return build_engines(pairs, environment="ci",
                             allowed_hosts=frozenset(fv.host_of(k) for k in keys),
                             overrides={k: f"https://{fv.host_of(k)}" for k in keys},
                             app_credentials_dir=apps, inner_transport=transport)


def _service(keys=OAUTH_KEYS, *, apps=True):
    api, vendors = fv.fake_all(tuple(keys))
    transport = TokenVendors(api)
    engines = _engines(tuple(keys), transport)
    hosts = {fv.host_of(k) for k in keys} | {urlsplit(_token_url(k)).hostname for k in keys
                                              if "oauth" in fv.load(k)[0]["auth"]}
    svc = OAuthService(engines, environment="ci",
                       base_urls={k: f"https://{fv.host_of(k)}" for k in keys},
                       allowed_hosts=frozenset(hosts), egress_proxy=None,
                       apps={k: APP for k in keys} if apps else {},
                       inner_transport=transport)
    return svc, transport, vendors


def _call(headers: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(headers=headers or {})


def _run(coro):
    return asyncio.run(coro)


def _form(req: httpx2.Request) -> dict[str, str]:
    assert req.headers["content-type"] == "application/x-www-form-urlencoded"
    return {k: v[0] for k, v in parse_qs(req.content.decode()).items()}


def _query(req: httpx2.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}


# ── catalog + data shape ─────────────────────────────────────────────────────


def test_the_hidden_tools_are_their_own_server_not_in_any_vendor_catalog():
    catalog = load_catalog(CATALOG_PATH)
    assert catalog.server_key == OAUTH_SERVER_KEY
    assert set(catalog.tools) == {"oauth_authorize_url", "oauth_exchange_code",
                                  "oauth_refresh", "oauth_revoke"}
    for key in fv.ALL_VENDORS:
        names = {t["name"] for t in fv.load(key)[1]["tools"]}
        assert not names & set(catalog.tools), key
    # a secret never travels as an argument of refresh / revoke (token header only)
    for name in ("oauth_refresh", "oauth_revoke"):
        assert set(catalog.tools[name].input_schema["properties"]) == {"server_key"}


def test_no_vendor_name_in_the_oauth_code():
    text = "".join((ADAPTER / f).read_text(encoding="utf-8")
                   for f in ("vr_oauth.py", "vr_oauth_spec.py", "server.py"))
    assert not re.search(r"facebook|tiktok|zalo|instagram|whatsapp|acme|meta-", text, re.I)


@pytest.mark.parametrize("key", OAUTH_KEYS)
def test_every_oauth_profile_compiles(key):
    engines, _, _ = fv.make_engines((key,))
    assert oauth_spec(engines[key].profile) is not None


def test_a_static_token_vendor_has_no_oauth_tools():
    svc, _, _ = _service(("meta-whatsapp",))
    assert svc.server_keys == []
    with pytest.raises(ToolFailure) as err:
        _run(svc.authorize_url({"server_key": "meta-whatsapp", "redirect_uri": REDIRECT,
                                "state": STATE}, _call()))
    assert err.value.code == "invalid_arguments"


# ── authorize URL ────────────────────────────────────────────────────────────


def test_authorize_url_standard_oauth_with_pkce():
    svc, _, _ = _service(("acme-social",))
    out = _run(svc.authorize_url({"server_key": "acme-social", "state": STATE,
                                  "redirect_uri": REDIRECT.format(key="acme-social"),
                                  "code_challenge": "C" * 43}, _call()))
    q = parse_qs(urlsplit(out["authorize_url"]).query)
    assert q["response_type"] == ["code"] and q["client_id"] == [fv.SAMPLE_APP_KEY]
    assert q["code_challenge"] == ["C" * 43] and q["code_challenge_method"] == ["S256"]
    assert q["scope"] == ["mentions.read mentions.reply"] and q["state"] == [STATE]
    assert fv.SAMPLE_APP_SECRET not in out["authorize_url"]  # the browser never sees it


def test_pkce_is_required_when_the_profile_says_so():
    svc, _, _ = _service(("zalo-oa",))
    with pytest.raises(ToolFailure) as err:
        _run(svc.authorize_url({"server_key": "zalo-oa", "state": STATE,
                                "redirect_uri": REDIRECT.format(key="zalo-oa")}, _call()))
    assert err.value.code == "invalid_arguments"


def test_authorize_url_vendor_params_are_data():
    svc, _, _ = _service(("meta-pages", "tiktok-shop"))
    meta = _run(svc.authorize_url({"server_key": "meta-pages", "state": STATE,
                                   "redirect_uri": REDIRECT.format(key="meta-pages"),
                                   "code_challenge": "C" * 43}, _call()))
    q = parse_qs(urlsplit(meta["authorize_url"]).query)
    assert q["scope"][0].startswith("pages_show_list,")  # comma-joined (scope_separator)
    assert "code_challenge" not in q and meta["pkce"] is False
    shop = _run(svc.authorize_url({"server_key": "tiktok-shop", "state": STATE,
                                   "redirect_uri": REDIRECT.format(key="tiktok-shop")}, _call()))
    assert parse_qs(urlsplit(shop["authorize_url"]).query) == {
        "service_id": [fv.SAMPLE_APP_KEY], "state": [STATE]}


def test_missing_app_credentials_fail_closed():
    svc, transport, _ = _service(("acme-social",), apps=False)
    with pytest.raises(ToolFailure) as err:
        _run(svc.exchange_code({"server_key": "acme-social", "code": CODE,
                                "redirect_uri": REDIRECT.format(key="acme-social")}, _call()))
    assert err.value.code == "internal" and transport.requests == []


# ── code exchange per profile (bytes the vendor received) ───────────────────


def test_exchange_standard_form_post_with_verifier():
    svc, t, _ = _service(("acme-social",))
    t.on("POST", _token_url("acme-social"), 200,
         {"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
          "scope": "mentions.read mentions.reply", "account_id": "acme.page.1",
          "account_name": "Acme Page"})
    out = _run(svc.exchange_code({"server_key": "acme-social", "code": CODE,
                                  "redirect_uri": REDIRECT.format(key="acme-social"),
                                  "code_verifier": "V" * 64}, _call()))
    form = _form(t.requests[0])
    assert form == {"grant_type": "authorization_code", "code": CODE,
                    "redirect_uri": REDIRECT.format(key="acme-social"),
                    "client_id": fv.SAMPLE_APP_KEY, "client_secret": fv.SAMPLE_APP_SECRET,
                    "code_verifier": "V" * 64}
    assert out["accounts"] == [{
        "account_ref": "acme.page.1", "account_kind": "page", "display_name": "Acme Page",
        "scopes": ["mentions.read", "mentions.reply"], "access_token": ACCESS,
        "refresh_token": REFRESH, "expires_in": 3600, "refresh_expires_in": None}]


def test_exchange_upgrade_then_one_connection_per_page():
    svc, t, vendors = _service(("meta-pages",))
    url = _token_url("meta-pages")
    t.on("GET", url, 200, {"access_token": USER_TOKEN, "expires_in": 3600})
    t.on("GET", url, 200, {"access_token": LONG_TOKEN, "expires_in": 5184000})
    t.on("GET", f"https://{fv.host_of('meta-pages')}/v26.0/me/accounts", 200, {"data": [
        {"id": "1001", "name": "Trang A", "access_token": PAGE_TOKEN},
        {"id": "not an id!", "name": "bad", "access_token": PAGE_TOKEN}]})
    out = _run(svc.exchange_code({"server_key": "meta-pages", "code": CODE,
                                  "redirect_uri": REDIRECT.format(key="meta-pages")}, _call()))
    exchange, upgrade, accounts = t.requests
    assert exchange.method == "GET" and _query(exchange)["code"] == CODE
    assert _query(upgrade) == {"grant_type": "fb_exchange_token",
                               "client_id": fv.SAMPLE_APP_KEY,
                               "client_secret": fv.SAMPLE_APP_SECRET,
                               "fb_exchange_token": USER_TOKEN}
    assert _query(accounts)["access_token"] == LONG_TOKEN  # profile token placement
    assert _query(accounts)["fields"] == "id,name,access_token"
    # one row per opaque page id; the non-opaque "id" is dropped, never stored
    assert out["accounts"] == [{"account_ref": "1001", "account_kind": "page",
                                "display_name": "Trang A", "scopes": [],
                                "access_token": PAGE_TOKEN, "refresh_token": None,
                                "expires_in": None, "refresh_expires_in": None}]
    assert vendors["meta-pages"].requests == []


def test_exchange_signed_accounts_request_and_epoch_expiry(monkeypatch):
    import vr_oauth_spec

    monkeypatch.setattr(vr_oauth_spec.time, "time", lambda: 1_000_000)
    svc, t, _ = _service(("tiktok-shop",))
    t.on("GET", _token_url("tiktok-shop"), 200, {"code": 0, "data": {
        "access_token": ACCESS, "access_token_expire_in": 1_000_000 + 604800,
        "refresh_token": REFRESH, "refresh_token_expire_in": 1_000_000 + 7776000,
        "granted_scopes": ["seller.order.info", "seller.product.basic"],
        "seller_name": "Shop test"}})
    t.on("GET", f"https://{fv.host_of('tiktok-shop')}/authorization/202309/shops", 200,
         {"code": 0, "data": {"shops": [{"cipher": "GCP_SAMPLE_CIPHER_1", "name": "Shop VN"}]}})
    out = _run(svc.exchange_code({"server_key": "tiktok-shop", "code": CODE,
                                  "redirect_uri": REDIRECT.format(key="tiktok-shop")}, _call()))
    token_req, shops_req = t.requests
    assert _query(token_req) == {"app_key": fv.SAMPLE_APP_KEY, "app_secret":
                                 fv.SAMPLE_APP_SECRET, "auth_code": CODE,
                                 "grant_type": "authorized_code"}
    assert shops_req.headers["x-tts-access-token"] == ACCESS
    assert {"sign", "app_key", "timestamp"} <= set(_query(shops_req))  # HMAC signed
    account = out["accounts"][0]
    assert account["account_ref"] == "GCP_SAMPLE_CIPHER_1"  # shop_cipher = account_ref
    assert account["expires_in"] == 604800 and account["refresh_expires_in"] == 7776000


def test_exchange_json_body_and_accounts_from_the_token_answer():
    svc, t, _ = _service(("tiktok-ads",))
    t.on("POST", _token_url("tiktok-ads"), 200, {"code": 0, "data": {
        "access_token": ACCESS, "advertiser_ids": ["7001", "7002"], "scope": [4, 1]}})
    out = _run(svc.exchange_code({"server_key": "tiktok-ads", "code": CODE,
                                  "redirect_uri": REDIRECT.format(key="tiktok-ads")}, _call()))
    req = t.requests[0]
    assert req.headers["content-type"] == "application/json"
    assert json.loads(req.content) == {"app_id": fv.SAMPLE_APP_KEY,
                                       "secret": fv.SAMPLE_APP_SECRET, "auth_code": CODE}
    assert [a["account_ref"] for a in out["accounts"]] == ["7001", "7002"]
    assert all(a["access_token"] == ACCESS for a in out["accounts"])


def test_exchange_form_with_secret_header_pkce_and_callback_account():
    svc, t, _ = _service(("zalo-oa",))
    t.on("POST", _token_url("zalo-oa"), 200,
         {"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": "90000"})
    out = _run(svc.exchange_code({"server_key": "zalo-oa", "code": CODE,
                                  "redirect_uri": REDIRECT.format(key="zalo-oa"),
                                  "code_verifier": "V" * 64,
                                  "callback": {"oa_id": "4400123", "other": "x"}}, _call()))
    req = t.requests[0]
    assert req.headers["secret_key"] == fv.SAMPLE_APP_SECRET
    assert _form(req) == {"code": CODE, "app_id": fv.SAMPLE_APP_KEY,
                          "grant_type": "authorization_code", "code_verifier": "V" * 64}
    assert out["accounts"][0]["account_ref"] == "4400123"
    assert out["accounts"][0]["account_kind"] == "oa"
    assert out["accounts"][0]["expires_in"] == 90000  # digit string normalised


def test_a_200_with_a_vendor_error_code_is_refused_without_its_body():
    svc, t, _ = _service(("tiktok-shop",))
    t.on("GET", _token_url("tiktok-shop"), 200,
         {"code": 105002, "message": "SAMPLE-VENDOR-BODY auth code expired"})
    with pytest.raises(ToolFailure) as err:
        _run(svc.exchange_code({"server_key": "tiktok-shop", "code": CODE,
                                "redirect_uri": REDIRECT.format(key="tiktok-shop")}, _call()))
    assert err.value.code == "upstream_unauthorized"
    assert "SAMPLE-VENDOR-BODY" not in err.value.message and CODE not in err.value.message


def test_a_vendor_4xx_is_refused_without_its_body():
    svc, t, _ = _service(("acme-social",))
    t.on("POST", _token_url("acme-social"), 400,
         {"error": "invalid_grant", "error_description": "SAMPLE-VENDOR-BODY"})
    with pytest.raises(ToolFailure) as err:
        _run(svc.exchange_code({"server_key": "acme-social", "code": CODE,
                                "redirect_uri": REDIRECT.format(key="acme-social")}, _call()))
    assert err.value.code == "upstream_unauthorized"
    assert "SAMPLE-VENDOR-BODY" not in err.value.message


def test_no_account_granted_is_not_found():
    svc, t, _ = _service(("tiktok-ads",))
    t.on("POST", _token_url("tiktok-ads"), 200, {"code": 0, "data": {
        "access_token": ACCESS, "advertiser_ids": []}})
    with pytest.raises(ToolFailure) as err:
        _run(svc.exchange_code({"server_key": "tiktok-ads", "code": CODE,
                                "redirect_uri": REDIRECT.format(key="tiktok-ads")}, _call()))
    assert err.value.code == "not_found"


# ── refresh / revoke (token in the header, never an argument) ───────────────


def test_refresh_rotating_pair_from_the_token_header():
    svc, t, _ = _service(("zalo-oa",))
    t.on("POST", _token_url("zalo-oa"), 200,
         {"access_token": "SAMPLE-ACCESS-2", "refresh_token": "SAMPLE-REFRESH-2",
          "expires_in": 90000})
    out = _run(svc.refresh({"server_key": "zalo-oa"}, _call({"x-vendor-token": REFRESH})))
    assert _form(t.requests[0]) == {"refresh_token": REFRESH, "app_id": fv.SAMPLE_APP_KEY,
                                    "grant_type": "refresh_token"}
    assert out == {"access_token": "SAMPLE-ACCESS-2", "refresh_token": "SAMPLE-REFRESH-2",
                   "expires_in": 90000, "refresh_expires_in": None, "scopes": []}


def test_refresh_custom_path_on_the_token_host():
    svc, t, _ = _service(("tiktok-shop",))
    # the profile's refresh path is ABSOLUTE on the token host (no vendor prefix)
    token = urlsplit(_token_url("tiktok-shop"))
    refresh_url = f"{token.scheme}://{token.netloc}/api/v2/token/refresh"
    t.on("GET", refresh_url, 200, {"code": 0, "data": {
        "access_token": "SAMPLE-ACCESS-2", "refresh_token": "SAMPLE-REFRESH-2"}})
    _run(svc.refresh({"server_key": "tiktok-shop"}, _call({"x-vendor-token": REFRESH})))
    assert _query(t.requests[0])["refresh_token"] == REFRESH


def test_refresh_without_a_token_header_makes_no_request():
    svc, t, _ = _service(("zalo-oa",))
    with pytest.raises(ToolFailure) as err:
        _run(svc.refresh({"server_key": "zalo-oa"}, _call()))
    assert err.value.code == "upstream_unauthorized" and t.requests == []


def test_refresh_none_profile_is_refused():
    svc, t, _ = _service(("meta-pages",))
    with pytest.raises(ToolFailure):
        _run(svc.refresh({"server_key": "meta-pages"}, _call({"x-vendor-token": REFRESH})))
    assert t.requests == []


def test_revoke_supported_and_unsupported():
    svc, t, _ = _service(("acme-social", "meta-pages"))
    t.on("POST", _token_url("acme-social").rsplit("/oauth/token", 1)[0] + "/oauth/revoke",
         200, {})
    assert _run(svc.revoke({"server_key": "acme-social"},
                           _call({"x-vendor-token": ACCESS}))) == {"revoked": True,
                                                                    "vendor_supported": True}
    assert _form(t.requests[0])["token"] == ACCESS
    assert _run(svc.revoke({"server_key": "meta-pages"}, _call({"x-vendor-token": ACCESS}))) == \
        {"revoked": False, "vendor_supported": False}
    assert len(t.requests) == 1


# ── egress rules on the OAuth path ──────────────────────────────────────────


def test_a_token_host_outside_the_allow_list_stops_start_up():
    api, _ = fv.fake_all(("acme-social",))
    engines = _engines(("acme-social",), api)
    with pytest.raises(EgressConfigError):
        OAuthService(engines, environment="ci",
                     base_urls={"acme-social": f"https://{fv.host_of('acme-social')}"},
                     allowed_hosts=frozenset({fv.host_of("acme-social")}), egress_proxy=None,
                     apps={"acme-social": APP}, inner_transport=api)


def test_an_internet_token_host_needs_the_egress_proxy():
    api, _ = fv.fake_all(("tiktok-shop",))
    engines = _engines(("tiktok-shop",), api)
    with pytest.raises(EgressConfigError):
        OAuthService(engines, environment="uat",
                     base_urls={"tiktok-shop": f"https://{fv.host_of('tiktok-shop')}"},
                     allowed_hosts=frozenset({"auth.tiktok-shops.com"}), egress_proxy=None,
                     apps={"tiktok-shop": APP})


def test_oauth_never_logs_a_token_or_a_code(caplog):
    caplog.set_level(logging.DEBUG)
    svc, t, _ = _service(("zalo-oa", "acme-social"))
    t.on("POST", _token_url("zalo-oa"), 200,
         {"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 90000})
    t.on("POST", _token_url("acme-social"), 401, {"error": ACCESS})
    _run(svc.exchange_code({"server_key": "zalo-oa", "code": CODE, "code_verifier": "V" * 64,
                            "redirect_uri": REDIRECT.format(key="zalo-oa"),
                            "callback": {"oa_id": "4400123"}}, _call()))
    _run(svc.refresh({"server_key": "zalo-oa"}, _call({"x-vendor-token": REFRESH})))
    with pytest.raises(ToolFailure):
        _run(svc.exchange_code({"server_key": "acme-social", "code": CODE,
                                "redirect_uri": REDIRECT.format(key="acme-social")}, _call()))
    text = caplog.text
    for value in (ACCESS, REFRESH, CODE, fv.SAMPLE_APP_SECRET, "V" * 64):
        assert value not in text
